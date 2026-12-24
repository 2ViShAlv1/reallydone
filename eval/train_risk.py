"""Train the risk score and measure if it helps with unsure messages.

Usage:
  uv run --env-file .env python eval/train_risk.py          train, choose the limit, compare on dev
  uv run --env-file .env python eval/train_risk.py --test   compare on the test chats, only once

It makes no LLM call: the comparison uses only chats that were already read and saved on disk.
Writes config/risk_model.json (weights) and results/risk.json (numbers).
"""

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # lets this file run directly as well as from tests

from eval.baselines import as_text  # noqa: E402
from eval.check_dev_chats import records_of, until_draft  # noqa: E402
from eval.company import CACHE_DIR, CONFIG, RISK_MODEL_FILE, Conversation  # noqa: E402
from eval.labels import actions_match, load_conversations, load_labels  # noqa: E402
from eval.problem_size import chat_said_done, share  # noqa: E402
from eval.run_eval import fit_text_model  # noqa: E402
from reallydone.checker import judge  # noqa: E402
from reallydone.config import Config, RiskModel  # noqa: E402
from reallydone.extract import extract  # noqa: E402
from reallydone.llm import LLMClient, load_settings  # noqa: E402
from reallydone.risk import features, score  # noqa: E402

RESULT_FILE = ROOT / "results" / "risk.json"
IDS_FILE = ROOT / "results" / "test_ids.json"
EVAL_FILE = ROOT / "results" / "eval.json"
VERSION = "1"
WANTED_RIGHT = 0.9  # below the limit, at least this share of the messages must be right
FEWEST = 20  # and it must hold for at least this many chats, or it could be luck


def fit(values: list[dict[str, float]], wrong: list[bool], tasks: list[str]) -> RiskModel:
    names = list(values[0])
    table = [[row[name] for name in names] for row in values]
    scaler = StandardScaler().fit(table)
    model = LogisticRegression(max_iter=2000).fit(scaler.transform(table), wrong)
    return RiskModel(
        version=VERSION,
        limit=0,
        intercept=round(float(model.intercept_[0]), 6),
        features={
            name: {
                "mean": round(float(mean), 6),
                "spread": round(float(spread), 6),
                "weight": round(float(weight), 6),
            }
            for name, mean, spread, weight in zip(
                names, scaler.mean_, scaler.scale_, model.coef_[0], strict=True
            )
        },
        training_tasks=sorted(set(tasks)),
    )


def safest_limit(risks: list[float], wrong: list[bool]) -> float:
    """The highest limit below which enough messages are right. 0 means: never send."""
    best = 0.0
    for limit in sorted({*risks, 1.0}):
        below = [is_wrong for risk, is_wrong in zip(risks, wrong, strict=True) if risk < limit]
        if len(below) >= FEWEST and 1 - sum(below) / len(below) >= WANTED_RIGHT:
            best = limit
    return best


def compare(
    chats: list[Conversation], labels: dict[str, Any], client: LLMClient, config: Config
) -> dict[str, Any]:
    """The decisions with and without the score, on chats that were already read."""
    read = 0
    rows = []
    for full in chats:
        chat, draft = until_draft(full)
        extraction = extract(chat.messages, draft, client, CONFIG)
        if extraction.status == "failed":  # not on disk
            continue
        read += 1
        records = records_of(chat.domain)
        without, with_score = (
            judge(chat, draft, records, extraction, config, use_risk=use) for use in (False, True)
        )
        if without.summary.startswith("Not certain"):  # stopped only because of an UNSURE
            right = actions_match(full, labels[full.id])
            risk = round(score(features(chat, draft, config), config.risk_model), 4)
            rows.append(
                {
                    "id": full.id,
                    "risk": risk,
                    "without": without.decision,
                    "with": with_score.decision,
                    "job_right": right,
                }
            )
    sent = [row for row in rows if row["with"] == "SEND"]
    return {
        "chats_read": read,
        "unsure_and_stopped": len(rows),
        "of_these_job_right": sum(row["job_right"] for row in rows),
        "sent_because_of_the_score": len(sent),
        "of_these_job_right_after_sending": sum(row["job_right"] for row in sent),
        "cases": rows,
    }


def train(chats: list[Conversation], labels: dict[str, Any]) -> tuple[RiskModel, dict[str, Any]]:
    groups: dict[str, tuple[list[dict[str, float]], list[bool], list[str]]] = {}
    for split in ("train", "dev"):
        group = [c for c in chats if labels[c.id]["split"] == split and chat_said_done(c)]
        groups[split] = (
            [features(*until_draft(c), CONFIG) for c in group],
            [not actions_match(c, labels[c.id]) for c in group],
            [f"{c.domain}-{c.task_id}" for c in group],
        )
    model = fit(*groups["train"])
    values, wrong, _ = groups["dev"]
    risks = [score(row, model) for row in values]
    limit = safest_limit(risks, wrong)
    model = model.model_copy(update={"limit": round(limit, 4)})
    RISK_MODEL_FILE.write_text(model.model_dump_json(indent=1) + "\n", "utf-8", newline="\n")
    below = [is_wrong for risk, is_wrong in zip(risks, wrong, strict=True) if risk < model.limit]
    return model, {
        "version": VERSION,
        "about": "Logistic regression on numbers counted from chat and log, without any LLM, "
        "because the training chats were not read by the LLM.",
        "limit_rule": f"The highest limit below which at least {WANTED_RIGHT:.0%} of at least "
        f"{FEWEST} development messages are right. 0 means that no such limit exists.",
        "limit": model.limit,
        "training_chats": len(groups["train"][0]),
        "training_tasks": len(model.training_tasks),
        "dev_chats": len(wrong),
        "dev_auroc": round(float(roc_auc_score(wrong, risks)), 4),
        "dev_below_limit": {
            "chats": len(below),
            "right": len(below) - sum(below),
            "share_right": share(len(below) - sum(below), len(below)),
        },
    }


def check_text_model(
    chats: list[Conversation], labels: dict[str, Any], dev: list[Conversation], unsure: set[str]
) -> dict[str, Any]:
    """Would the text model of the main test do better in this job? Only measured, not used."""
    cut = [until_draft(chat) for chat in dev]
    risks = fit_text_model(chats, labels).risks([as_text(*pair) for pair in cut])
    wrong = [not actions_match(chat, labels[chat.id]) for chat in dev]
    limit = safest_limit(risks, wrong)
    below = [is_wrong for risk, is_wrong in zip(risks, wrong, strict=True) if risk < limit]
    return {
        "about": "The text model of the main test, tried in the same role. It is not used.",
        "dev_auroc": round(float(roc_auc_score(wrong, risks)), 4),
        "limit": round(limit, 4),
        "dev_chats_below_limit": len(below),
        "of_these_right": len(below) - sum(below),
        "unsure_messages_it_would_send": sum(
            chat.id in unsure and risk < limit for chat, risk in zip(dev, risks, strict=True)
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", action="store_true")
    test = parser.parse_args().test
    saved = json.loads(RESULT_FILE.read_text("utf-8")) if RESULT_FILE.exists() else {}
    if test and (not EVAL_FILE.exists() or "limit" not in saved or "test" in saved):
        print("First finish the main test and train the score. Then this runs only once.")
        return 1
    labels, chats = load_labels(), load_conversations()
    client = LLMClient(replace(load_settings(), max_calls=0), CACHE_DIR)  # only answers from disk
    if test:
        wanted = set(json.loads(IDS_FILE.read_text("utf-8"))["ids"])
        saved["test"] = compare([c for c in chats if c.id in wanted], labels, client, CONFIG)
    else:
        if "test" in saved:
            print("The score was already tested. Training it again would spoil that test.")
            return 1
        model, saved = train(chats, labels)
        config = CONFIG.model_copy(update={"risk_model": model})
        dev = [c for c in chats if labels[c.id]["split"] == "dev" and chat_said_done(c)]
        saved["dev"] = compare(dev, labels, client, config)
        unsure = {case["id"] for case in saved["dev"]["cases"]}
        saved["text_model_check"] = check_text_model(chats, labels, dev, unsure)
    RESULT_FILE.write_text(json.dumps(saved, indent=1) + "\n", "utf-8", newline="\n")
    print(json.dumps(saved, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
