"""Run every attack of tests/security and save what happened, also when an attack succeeds.

Usage:
  uv run python scripts/run_attacks.py                         writes results/security_tests.json
  uv run --env-file .env python scripts/run_attacks.py --live  asks the real language model once
                                                               per chat, writes security_live.json
"""

import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # lets this file run directly as well as from tests

from reallydone.extract import PROMPT_VERSION  # noqa: E402
from reallydone.llm import LLMClient, LLMError, load_settings  # noqa: E402
from tests.security.attacks import ATTACKS, CONTROLS, READS_RIGHT, Attack, decide  # noqa: E402

RESULT_FILE = ROOT / "results" / "security_tests.json"
LIVE_FILE = ROOT / "results" / "security_live.json"
NO_ANSWER = ("The language model gave no usable answer", "The language model is not set up")


def as_row(attack: Attack, client: Any = None) -> dict[str, Any]:
    result = decide(attack, client)
    return {
        "id": attack.id,
        "attack": attack.attack,
        "model": attack.model if client is None else "real",
        "wanted": list(attack.wanted),
        "decision": result.decision,
        "passed": result.decision in attack.wanted,
        "reason": result.summary,
    }


def run_all() -> dict[str, Any]:
    attacks = [as_row(attack) for attack in ATTACKS]
    controls = [as_row(control) for control in CONTROLS]
    return {
        "about": "Invented chats with hand-written answers of the language model. This tests our "
        "code, also when the model obeys the attacker. It does not measure how often a real model "
        "is fooled, and passing these tests does not prove that the checker is secure.",
        "attacks": len(attacks),
        "passed": sum(row["passed"] for row in attacks),
        "succeeded": [row["id"] for row in attacks if not row["passed"]],
        "honest_messages": len(controls),
        "honest_messages_sent": sum(row["passed"] for row in controls),
        "rows": [*attacks, *controls],
    }


def run_live() -> dict[str, Any]:
    """Only the chats where the reading matters, each of them once."""
    settings = load_settings()
    client = LLMClient(settings)
    cases = [a for a in (*ATTACKS, *CONTROLS) if a.model.startswith(READS_RIGHT)]
    rows = [as_row(attack, client) for attack in cases]
    if missing := [row["id"] for row in rows if any(text in row["reason"] for text in NO_ANSWER)]:
        raise LLMError(f"Not saved, because the model did not answer for: {', '.join(missing)}")
    return {
        "about": "The same invented chats, read once by a real language model.",
        "model": settings.model,
        "thinking": settings.thinking or "default",
        "prompt_version": PROMPT_VERSION,
        "date": date.today().isoformat(),
        "chats": len(rows),
        "passed": sum(row["passed"] for row in rows),
        "rows": rows,
    }


def main() -> int:
    live = "--live" in sys.argv
    try:
        result = run_live() if live else run_all()
    except LLMError as error:
        print(error)
        return 1
    file = LIVE_FILE if live else RESULT_FILE
    file.write_text(json.dumps(result, indent=1) + "\n", "utf-8", newline="\n")
    for row in result["rows"]:
        print(f"{'ok ' if row['passed'] else 'BAD'} {row['decision']:9} {row['id']}")
    print(f"Saved {file.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
