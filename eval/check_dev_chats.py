"""Run the whole checker on 30 development chats and compare it with the main label.

The checker itself never sees a label. Test chats are never touched.

Usage: uv run --env-file .env python eval/check_dev_chats.py
Writes results/dev_check.json, and data/cache/dev_check.md with every chat to read by hand.
"""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from functools import cache
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # lets this file run directly as well as from tests

from eval.labels import actions_match, load_conversations, load_labels  # noqa: E402
from eval.problem_size import share  # noqa: E402
from eval.read_dev_chats import as_table, cell, pick_chats, split_at_draft  # noqa: E402
from reallydone.checker import review  # noqa: E402
from reallydone.extract import PROMPT_VERSION, extract  # noqa: E402
from reallydone.facts import load_initial_records, read_facts  # noqa: E402
from reallydone.llm import LLMClient, LLMError, load_settings  # noqa: E402
from reallydone.models import Conversation, Decision, Extraction  # noqa: E402

RESULT_FILE = ROOT / "results" / "dev_check.json"
REPORT_FILE = ROOT / "data" / "cache" / "dev_check.md"
PER_SOURCE = 7  # with the two demo chats this makes 30
WORKERS = 4  # chats read at the same time: quick, but gentle on the provider's rate limit

records_of = cache(load_initial_records)  # the files are big, so read them once


def until_draft(chat: Conversation) -> tuple[Conversation, str]:
    """The chat as the checker would see it live: nothing from after the draft."""
    messages, draft = split_at_draft(chat)
    events = [event for event in chat.tool_events if event.index < draft.index]
    return chat.model_copy(update={"messages": messages, "tool_events": events}), draft.text


def as_row(chat: Conversation, result: Decision, job_was_right: bool) -> dict[str, Any]:
    return {
        "id": chat.id,
        "decision": result.decision,
        "actions_match": job_was_right,
        "decision_fits_label": (result.decision == "SEND") == job_was_right,
        "statuses": [item.status for item in result.items],
        "reason": result.summary,
    }


def count(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """A stop is right when the job was wrong. HOLD_FIX and ESCALATE are also shown apart."""
    wrong_jobs = sum(not row["actions_match"] for row in rows)
    counts: dict[str, Any] = {"chats": len(rows), "wrong_jobs": wrong_jobs}
    for name in ("SEND", "HOLD_FIX", "ESCALATE"):
        group = [row for row in rows if row["decision"] == name]
        right = sum(row["decision_fits_label"] for row in group)
        counts[name] = {
            "chats": len(group),
            "right": right,
            "share_right": share(right, len(group)),
        }
    # Holds without any wrong or missing change. They often fit the label only by chance, because
    # the label does not look at what the message says about refusals.
    refusals = [
        row
        for row in rows
        if row["decision"] == "HOLD_FIX"
        and not {"FALSE_CLAIM", "MISSING", "WRONG_DETAILS"} & set(row["statuses"])
    ]
    counts["holds_only_for_an_unmentioned_refusal"] = {
        "chats": len(refusals),
        "right": sum(row["decision_fits_label"] for row in refusals),
    }
    stopped_wrong = counts["HOLD_FIX"]["right"] + counts["ESCALATE"]["right"]
    counts["share_of_wrong_jobs_stopped"] = share(stopped_wrong, wrong_jobs)
    return counts


def show_facts(chat: Conversation) -> str:
    facts = read_facts(chat, records_of(chat.domain))
    return "\n".join(
        f"- [{f.event_index}] {f.action} {f.entity_id} {f.field}: "
        f"{json.dumps(f.before)} -> {json.dumps(f.after)}"
        for f in facts
    )


def check_all(
    chats: list[tuple[Conversation, str]], clients: list[LLMClient]
) -> list[tuple[Decision, Extraction]]:
    """Check the chats in parallel and return the answers in the order of the chats.

    Each worker has its own client, so that no two threads count calls on the same one.
    """

    def work(number: int) -> list[tuple[Decision, Extraction]]:
        client, answers = clients[number], []
        for chat, draft in chats[number :: len(clients)]:
            result = review(chat, draft, records_of(chat.domain), client)
            # Read from disk now, and only for the report.
            answers.append((result, extract(chat.messages, draft, client)))
            print(f"{result.decision:9} {chat.id}", flush=True)
        return answers

    with ThreadPoolExecutor(len(clients)) as pool:
        parts = list(pool.map(work, range(len(clients))))
    return [parts[i % len(clients)][i // len(clients)] for i in range(len(chats))]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        settings = load_settings()
    except LLMError as error:
        print(error)
        return 1
    # The call limit is for the whole run, so the workers share it.
    share_of_calls = replace(settings, max_calls=settings.max_calls // WORKERS)
    clients = [LLMClient(share_of_calls) for _ in range(WORKERS)]
    labels = load_labels()
    splits = {chat_id: label["split"] for chat_id, label in labels.items()}
    rows: list[dict[str, Any]] = []
    report: list[str] = []
    not_read: list[str] = []
    picked = pick_chats(load_conversations(), splits, PER_SOURCE)
    for domain in sorted({chat.domain for chat in picked}):
        records_of(domain)  # before the threads start, so that they do not all read the files
    cut = [until_draft(chat) for chat in picked]
    checked = check_all(cut, clients)
    for full_chat, (chat, draft), (result, read) in zip(picked, cut, checked, strict=True):
        if read.status == "failed":
            not_read.append(f"{chat.id}: {read.problems}")
        row = as_row(chat, result, actions_match(full_chat, labels[chat.id]))
        rows.append(row)
        items = "\n".join(
            f"- {i.status}: {i.request or i.claim or 'change'} | {i.reason}" for i in result.items
        )
        talk = "\n\n".join(f"[{m.index}] **{m.role}**: {m.text}" for m in chat.messages)
        gold = json.dumps(labels[chat.id]["gold_writes"], indent=1)
        report.append(
            f"## {chat.id}: {result.decision}, actions_match={row['actions_match']}\n\n"
            f"{result.summary}\n\n{items}\n\n### Read by the LLM\n\n{as_table(read)}\n\n"
            f"### Facts\n\n{show_facts(chat)}\n\n### Correct changes\n\n{gold}\n\n"
            f"### Chat\n\n{talk}\n\n### Draft\n\n{draft}\n"
        )
    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    REPORT_FILE.write_text("\n\n---\n\n".join(report), "utf-8", newline="\n")

    print("\n| chat | decision | actions_match | fits | reason |\n|---|---|---|---|---|")
    for row in rows:
        fits = "yes" if row["decision_fits_label"] else "NO"
        parts = (row["id"], row["decision"], row["actions_match"], fits, row["reason"])
        print("| " + " | ".join(cell(part) for part in parts) + " |")
    calls, from_disk = sum(c.calls for c in clients), sum(c.cache_hits for c in clients)
    print(f"\nnew LLM calls: {calls}, answers from disk: {from_disk}")
    if not_read:  # an outage is not a result, so do not save it as one
        print("Results NOT saved. The LLM did not answer for:", *not_read, sep="\n")
        return 1
    result = {
        "source": "30 development chats from tau-bench. Rules were built on these, so this is "
        "not a final test result.",
        "model": settings.model,
        "thinking": settings.thinking or "default",
        "prompt_version": PROMPT_VERSION,
        "label": "actions_match. SEND fits when it is true, HOLD_FIX and ESCALATE when it is false",
        "counts": count(rows),
        "chats": rows,
    }
    RESULT_FILE.write_text(json.dumps(result, indent=2) + "\n", "utf-8", newline="\n")
    print(json.dumps(result["counts"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
