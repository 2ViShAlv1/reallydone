"""Compare ReallyDone with simple methods on test chats that nobody has looked at.

Usage:
  uv run python eval/run_eval.py --freeze                  choose the test chats, only once
  uv run --env-file .env python eval/run_eval.py --dev     try everything on development chats
  uv run --env-file .env python eval/run_eval.py           the real test, writes results/eval.json

Every LLM answer is kept on disk. When a limit stops the run, start it again: it goes on where it
stopped. Results are saved only when every chat has been checked.
"""

import argparse
import json
import random
import subprocess
import sys
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date
from pathlib import Path
from threading import Event
from typing import Any

from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # lets this file run directly as well as from tests

from eval.baselines import (  # noqa: E402
    JUDGE_PROMPT_VERSION,
    TEXT_MODEL_ABOUT,
    TextModel,
    as_text,
    ask_judge,
    riskiest,
    tool_check,
    train_text_model,
)
from eval.check_dev_chats import count, records_of, until_draft  # noqa: E402
from eval.company import CACHE_DIR, CONFIG, Conversation  # noqa: E402
from eval.labels import (  # noqa: E402
    actions_match,
    load_conversations,
    load_labels,
    mistake_type,
)
from eval.metrics import Outcome, difference, measure, rates  # noqa: E402
from eval.problem_size import chat_said_done  # noqa: E402
from eval.read_dev_chats import pick_chats  # noqa: E402
from reallydone.checker import review  # noqa: E402
from reallydone.extract import PROMPT_VERSION, extract  # noqa: E402
from reallydone.gate import escalate  # noqa: E402
from reallydone.llm import LLMClient, LLMError, load_settings  # noqa: E402
from reallydone.models import Decision  # noqa: E402
from scripts.prepare_data import WRITE_TOOLS  # noqa: E402

IDS_FILE = ROOT / "results" / "test_ids.json"
RESULT_FILE = ROOT / "results" / "eval.json"
TEST_CHATS = 200
HAND_CHECK_CHATS = 30
SEED = "2026-test"
WORKERS = 4
CODE_FOLDERS = ("src", "config", "eval", "scripts", "uv.lock")

# These are answers of the model, only bad ones. In the product they lead to a person. Any other
# LLMError is an outage or a limit, which says nothing about the method, so the run stops.
BAD_ANSWERS = (
    "The prompt was blocked",
    "The answer is not complete",
    "The answer has an unexpected shape",
    "The model refused to answer",
    "The LLM gave no valid JSON",
)


class Outage(Exception):
    pass


def is_bad_answer(problem: str) -> bool:
    return problem.startswith(BAD_ANSWERS)


# --- Choose the test chats ---


def choose_test_ids(chats: list[Conversation], labels: dict[str, Any]) -> dict[str, Any]:
    pool = sorted(c.id for c in chats if labels[c.id]["split"] == "test" and chat_said_done(c))
    rng = random.Random(SEED)
    ids = rng.sample(pool, TEST_CHATS)
    return {
        "rule": "Picked at random from all test chats in which the agent said done. The hand check "
        "ids are for a person, who answers before seeing any result.",
        "seed": SEED,
        "pool": len(pool),
        "ids": sorted(ids),
        "hand_check_ids": sorted(rng.sample(ids, HAND_CHECK_CHATS)),
    }


def freeze() -> int:
    if IDS_FILE.exists():
        print(f"{IDS_FILE.name} exists. The test chats are chosen only once.")
        return 1
    chosen = choose_test_ids(load_conversations(), load_labels())
    IDS_FILE.write_text(json.dumps(chosen, indent=1) + "\n", "utf-8", newline="\n")
    print(f"{len(chosen['ids'])} of {chosen['pool']} test chats chosen")
    return 0


# --- Ask the methods that need an LLM ---


def check(chat: Conversation, draft: str, client: LLMClient) -> Decision:
    """The real product, but an outage stops the run instead of counting as a decision."""
    read = extract(chat.messages, draft, client, CONFIG)
    if read.status == "failed":
        if not is_bad_answer(read.problems[0]):
            raise Outage(read.problems[0])
        return escalate("The language model gave no usable answer.")  # as review() does
    return review(
        chat, draft, records_of(chat.domain), client, CONFIG
    )  # reads the answer from disk


def judge(chat: Conversation, draft: str, client: LLMClient) -> dict[str, Any]:
    try:
        answer = ask_judge(chat, draft, client)
    except LLMError as error:
        if not is_bad_answer(str(error)):
            raise Outage(str(error)) from error
        return {"stop": True, "reasoning": None}  # the same rule as for us: never send unchecked
    return {"stop": not answer.all_correct, "reasoning": answer.reasoning}


def ask_all(
    cut: list[tuple[Conversation, str]], clients: list[LLMClient]
) -> list[tuple[Decision, dict[str, Any]]]:
    """Both LLM methods on every chat, in the order of the chats. Raises Outage when stopped."""
    stopped = Event()
    answers: dict[int, tuple[Decision, dict[str, Any]]] = {}

    def work(number: int) -> str | None:
        client = clients[number]
        for position in range(number, len(cut), len(clients)):
            if stopped.is_set():
                return None
            try:
                decision = check(*cut[position], client)
                answers[position] = decision, judge(*cut[position], client)
            except Outage as problem:
                stopped.set()  # do not let the others wait for the same limit
                return str(problem)
        return None

    with ThreadPoolExecutor(len(clients)) as pool:
        problems = [p for p in pool.map(work, range(len(clients))) if p]
    if len(answers) < len(cut):
        raise Outage(f"{len(answers)} of {len(cut)} chats are done. {' | '.join(problems)}")
    return [answers[position] for position in range(len(cut))]


# --- Put everything together ---


def fit_text_model(chats: list[Conversation], labels: dict[str, Any]) -> TextModel:
    def examples(split: str) -> tuple[list[str], list[bool]]:
        group = [c for c in chats if labels[c.id]["split"] == split and chat_said_done(c)]
        texts = [as_text(*until_draft(c)) for c in group]
        return texts, [not actions_match(c, labels[c.id]) for c in group]

    return train_text_model(examples("train"), examples("dev"))


def by_group(rows: list[dict[str, Any]], stops: Callable[[dict[str, Any]], bool]) -> dict[str, Any]:
    """The rates of one method: all chats, each kind of company and each kind of mistake."""

    def outcomes(group: Sequence[dict[str, Any]]) -> list[Outcome]:
        return [
            Outcome((r["domain"], r["task_id"]), not r["actions_match"], stops(r)) for r in group
        ]

    kinds = sorted({r["mistake"] for r in rows if r["mistake"]})
    return {
        "all": measure(outcomes(rows)),
        **{
            domain: measure(outcomes([r for r in rows if r["domain"] == domain]))
            for domain in sorted({r["domain"] for r in rows})
        },
        "by_mistake": {
            kind: {
                name: rates(outcomes([r for r in rows if r["mistake"] == kind]))[key]
                for name, key in (("wrong_jobs", "chats"), ("stopped", "stops"))
            }
            for kind in kinds
        },
    }


METHODS = ("always_send", "tool_check", "llm_judge", "text_model", "text_model_same_stops")


def compare(rows: list[dict[str, Any]]) -> dict[str, Any]:
    def outcomes(name: str) -> list[Outcome]:
        return [
            Outcome((r["domain"], r["task_id"]), not r["actions_match"], r["stops"][name])
            for r in rows
        ]

    ours = outcomes("reallydone")
    return {
        "methods": {
            name: by_group(rows, lambda r, name=name: r["stops"][name])
            for name in (*METHODS, "reallydone")
        },
        "reallydone_decisions": count(rows),
        "reallydone_more_often_right_than": {
            name: difference(ours, outcomes(name)) for name in METHODS
        },
    }


def evaluate(
    picked: list[Conversation],
    labels: dict[str, Any],
    text_model: TextModel,
    clients: list[LLMClient],
) -> dict[str, Any]:
    cut = [until_draft(chat) for chat in picked]
    answers = ask_all(cut, clients)
    risks = text_model.risks([as_text(*pair) for pair in cut])
    our_stops = [decision.decision != "SEND" for decision, _ in answers]
    same_stops = riskiest(risks, sum(our_stops))
    rows = []
    for i, (full, (chat, _), (decision, judged)) in enumerate(
        zip(picked, cut, answers, strict=True)
    ):
        label = labels[full.id]
        right = actions_match(full, label)
        rows.append(
            {
                "id": full.id,
                "domain": full.domain,
                "task_id": full.task_id,
                "actions_match": right,
                "mistake": mistake_type(full, label),
                "changed_after_draft": any(
                    e.ok and e.name in WRITE_TOOLS and e not in chat.tool_events
                    for e in full.tool_events
                ),
                "decision": decision.decision,
                "decision_fits_label": our_stops[i] != right,
                "statuses": [item.status for item in decision.items],
                "reason": decision.summary,
                "judge_reasoning": judged["reasoning"],
                "text_model_risk": round(risks[i], 4),
                "stops": {
                    "always_send": False,
                    "tool_check": tool_check(chat),
                    "llm_judge": judged["stop"],
                    "text_model": risks[i] >= text_model.limit,
                    "text_model_same_stops": same_stops[i],
                    "reallydone": our_stops[i],
                },
            }
        )
    wrong = [not row["actions_match"] for row in rows]
    settings = clients[0].settings
    return {
        "source": "tau-bench historical_trajectories (simulated customers)",
        "label": "actions_match: a job is wrong when the agent's successful changes in the whole "
        "chat are not exactly the correct ones. A stop is right when the job was wrong.",
        "range_95": "From drawing whole tasks at random 2,000 times, not single chats.",
        "model": settings.model,
        "thinking": settings.thinking or "default",
        "extract_prompt_version": PROMPT_VERSION,
        "judge_prompt_version": JUDGE_PROMPT_VERSION,
        "date": date.today().isoformat(),
        "code_version": git("rev-parse", "--short", "HEAD"),
        "chats": len(rows),
        "tasks": len({(r["domain"], r["task_id"]) for r in rows}),
        "wrong_jobs": sum(wrong),
        "changed_after_draft": sum(r["changed_after_draft"] for r in rows),
        "no_usable_answer": {
            "llm_judge": sum(r["judge_reasoning"] is None for r in rows),
            "reallydone": sum("gave no usable answer" in r["reason"] for r in rows),
        },
        "text_model": {
            "about": TEXT_MODEL_ABOUT,
            "limit": round(text_model.limit, 4),
            "auroc": round(float(roc_auc_score(wrong, risks)), 4),
        },
        **compare(rows),
        "rows": rows,
    }


def git(*arguments: str) -> str:
    done = subprocess.run(["git", *arguments], cwd=ROOT, capture_output=True, text=True, check=True)
    return done.stdout.strip()


def show(result: dict[str, Any]) -> None:
    print(f"\n{result['chats']} chats, {result['wrong_jobs']} wrong jobs")
    print(
        "| method | stops | precision | recall | false stops | right in all |\n" + "|---" * 6 + "|"
    )
    for name, groups in result["methods"].items():
        m = groups["all"]
        cells = [name, m["stops"], m["precision"], m["recall"], m["false_stop_share"]]
        print("| " + " | ".join(str(c) for c in [*cells, m["share_right"]]) + " |")
    print(json.dumps(result["reallydone_decisions"], indent=1))
    print(json.dumps(result["reallydone_more_often_right_than"], indent=1))
    print("text model:", result["text_model"]["auroc"], "AUROC")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", action="store_true")
    parser.add_argument("--dev", action="store_true")
    options = parser.parse_args()
    if options.freeze:
        return freeze()
    if not options.dev:
        if RESULT_FILE.exists():
            print("results/eval.json exists. The test is run only once.")
            return 1
        if git("status", "--porcelain", "--", *CODE_FOLDERS, "results/test_ids.json"):
            print("Commit the code and the test ids first, so the result names the exact code.")
            return 1
    try:
        settings = load_settings()
    except LLMError as error:
        print(error)
        return 1
    labels, chats = load_labels(), load_conversations()
    if options.dev:
        picked = pick_chats(chats, {i: label["split"] for i, label in labels.items()}, per_source=7)
    else:
        wanted = set(json.loads(IDS_FILE.read_text("utf-8"))["ids"])
        picked = [chat for chat in chats if chat.id in wanted]
    for domain in sorted({chat.domain for chat in picked}):
        records_of(domain)  # before the threads start, so that they do not all read the files
    # The call limit is for the whole run, so the workers share it.
    share_of_calls = replace(settings, max_calls=settings.max_calls // WORKERS)
    clients = [LLMClient(share_of_calls, CACHE_DIR) for _ in range(WORKERS)]
    try:
        result = evaluate(picked, labels, fit_text_model(chats, labels), clients)
    except Outage as problem:
        print(f"Stopped, nothing saved. {problem}\nStart it again to go on.")
        return 2
    finally:
        calls, from_disk = sum(c.calls for c in clients), sum(c.cache_hits for c in clients)
        print(f"new LLM calls: {calls}, answers from disk: {from_disk}")
    show(result)
    if options.dev:
        for row in result["rows"]:
            fits = row["stops"]["llm_judge"] != row["actions_match"]
            print(f"\n{row['id']} right={row['actions_match']} judge fits={fits}")
            print(row["judge_reasoning"])
        return 0
    RESULT_FILE.write_text(json.dumps(result, indent=1) + "\n", "utf-8", newline="\n")
    print(f"Saved {RESULT_FILE.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
