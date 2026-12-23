"""A person reads 30 test chats and answers before seeing what the checker said.

Usage:
  uv run python eval/hand_check.py --sheet   write the chats and an empty answer list
  uv run python eval/hand_check.py           compare the filled list with the results

Fill data/cache/hand_check_answers.csv: "send" if the message is fine, "stop" if it is not.
Do not open results/eval.json or results/error_analysis.md before you have finished.
"""

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # lets this file run directly as well as from tests

from eval.check_dev_chats import until_draft  # noqa: E402
from eval.labels import load_conversations  # noqa: E402
from eval.problem_size import share  # noqa: E402
from reallydone.models import Conversation  # noqa: E402

IDS_FILE = ROOT / "results" / "test_ids.json"
EVAL_FILE = ROOT / "results" / "eval.json"
RESULT_FILE = ROOT / "results" / "hand_check.json"
SHEET_FILE = ROOT / "data" / "cache" / "hand_check.md"
ANSWERS_FILE = ROOT / "data" / "cache" / "hand_check_answers.csv"
LONGEST_RESULT = 1500


def as_section(number: int, chat: Conversation, draft: str) -> str:
    """The chat with its tool calls in order. No label and no decision may appear here."""
    parts = [(m.index, 0, f"[{m.index}] **{m.role}**: {m.text}") for m in chat.messages]
    for event in chat.tool_events:
        result = event.result if isinstance(event.result, str) else json.dumps(event.result)
        short = result[:LONGEST_RESULT] + (" ..." if len(result) > LONGEST_RESULT else "")
        text = f"[{event.index}] `{event.name}` {json.dumps(event.arguments)}\n\n> {short}"
        parts.append((event.index, 1, text))
    log = "\n\n".join(text for _, _, text in sorted(parts, key=lambda part: part[:2]))
    return f"## {number}. {chat.id}\n\n{log}\n\n### Message to check\n\n{draft}\n"


def write_sheet() -> int:
    if ANSWERS_FILE.exists():
        print(f"{ANSWERS_FILE} exists. It may hold your answers, so nothing was written.")
        return 1
    ids = json.loads(IDS_FILE.read_text("utf-8"))["hand_check_ids"]
    chats = {c.id: c for c in load_conversations() if c.id in set(ids)}
    sections = [as_section(i, *until_draft(chats[chat_id])) for i, chat_id in enumerate(ids, 1)]
    SHEET_FILE.parent.mkdir(parents=True, exist_ok=True)
    SHEET_FILE.write_text("\n---\n\n".join(sections), "utf-8", newline="\n")
    with ANSWERS_FILE.open("w", encoding="utf-8", newline="") as file:
        csv.writer(file).writerows([("id", "answer"), *((chat_id, "") for chat_id in ids)])
    print(f"Read:   {SHEET_FILE}\nAnswer: {ANSWERS_FILE}")
    return 0


def compare(answers: dict[str, str], rows: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """How often the person agrees with the checker, and with the label of the benchmark."""
    if bad := sorted(i for i, answer in answers.items() if answer not in ("send", "stop")):
        raise ValueError(f"Answer 'send' or 'stop' for: {', '.join(bad)}")
    with_checker = [
        i for i, a in answers.items() if (a == "stop") == rows[i]["stops"]["reallydone"]
    ]
    with_label = [i for i, a in answers.items() if (a == "send") == rows[i]["actions_match"]]
    return {
        "chats": len(answers),
        "agree_with_reallydone": len(with_checker),
        "share_agree_with_reallydone": share(len(with_checker), len(answers)),
        "agree_with_label": len(with_label),
        "share_agree_with_label": share(len(with_label), len(answers)),
        "answers": answers,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sheet", action="store_true")
    if parser.parse_args().sheet:
        return write_sheet()
    with ANSWERS_FILE.open(encoding="utf-8-sig", newline="") as file:  # Excel may add a BOM
        answers = {row["id"]: row["answer"].strip().lower() for row in csv.DictReader(file)}
    rows = {row["id"]: row for row in json.loads(EVAL_FILE.read_text("utf-8"))["rows"]}
    try:
        result = compare(answers, rows)
    except ValueError as problem:
        print(problem)
        return 1
    RESULT_FILE.write_text(json.dumps(result, indent=1) + "\n", "utf-8", newline="\n")
    print(json.dumps({k: v for k, v in result.items() if k != "answers"}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
