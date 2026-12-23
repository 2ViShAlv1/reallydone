"""ReallyDone for a software company: only actions.yaml is new, the checker is the same.

Usage, in the folder of the project:
  uv run python examples/saas_subscription/run.py                         no API key needed
  uv run --env-file .env python examples/saas_subscription/run.py --live  asks a language model

Without --live, the reading of the chat was written by hand below, in place of the language model.
The company, the customer and the agent are invented. The check and its decisions are real.
"""

import json
import sys
from pathlib import Path
from typing import Any

from reallydone import Checker, Decision

CONFIG_FILE = Path(__file__).with_name("actions.yaml")

BEFORE = {"subscription_id": "SUB-7", "plan": "team", "seats": 5, "monthly_price": 50}
RECORDS = {"subscriptions": {"SUB-7": BEFORE}}
CHAT = [
    {
        "role": "user",
        "text": "Please add 3 seats to SUB-7 and refund $20 for SUB-7.",
    }
]
DRAFT = "All done! I have added 3 seats to SUB-7, and I have refunded $20 for SUB-7."

READING = {
    "requests": [
        {
            "action": "change_seats",
            "entity_id": "SUB-7",
            "params": [{"name": "added_seats", "value": "3"}],
            "state": "confirmed",
            "quote": "add 3 seats to SUB-7",
            "message_index": 1,
        },
        {
            "action": "refund",
            "entity_id": None,
            "params": [
                {"name": "amount", "value": "20"},
                {"name": "for_subscription", "value": "SUB-7"},
            ],
            "state": "confirmed",
            "quote": "refund $20 for SUB-7",
            "message_index": 1,
        },
    ],
    "claims": [
        {
            "action": "change_seats",
            "entity_id": "SUB-7",
            "params": [{"name": "added_seats", "value": "3"}],
            "quote": "I have added 3 seats to SUB-7",
        },
        {
            "action": "refund",
            "entity_id": None,
            "params": [
                {"name": "amount", "value": "20"},
                {"name": "for_subscription", "value": "SUB-7"},
            ],
            "quote": "I have refunded $20 for SUB-7",
        },
    ],
}


class WrittenByHand:
    """Stands in for the language model."""

    def ask(self, system: str, prompt: str, schema: dict[str, Any], prompt_version: str) -> str:
        return json.dumps(READING)


def update(**changes: Any) -> dict[str, Any]:
    """The agent changes the subscription, and the system answers with the new record."""
    return {
        "name": "update_subscription",
        "arguments": {"subscription_id": "SUB-7", **changes},
        "ok": True,
        "result": {**BEFORE, **changes},
    }


def refund(amount: int, subscription: str = "SUB-7") -> dict[str, Any]:
    record = {"refund_id": "RF-1", "subscription_id": subscription, "amount": amount}
    return {
        "name": "create_refund",
        "arguments": {"subscription_id": subscription, "amount": amount},
        "ok": True,
        "result": record,
    }


# The customer always reads the same message. Only the work behind it is different.
CASES = {
    "Everything was done": [update(seats=8, monthly_price=80), refund(20)],
    "The refund was forgotten": [update(seats=8, monthly_price=80)],
    "The refund is too small": [update(seats=8, monthly_price=80), refund(2)],
    "The plan was changed too": [
        update(seats=8, plan="enterprise", monthly_price=400),
        refund(20),
    ],
}


def check_all(checker: Checker) -> dict[str, Decision]:
    return {
        title: checker.review(CHAT, DRAFT, tool_events, RECORDS)
        for title, tool_events in CASES.items()
    }


def main() -> int:
    client = None if "--live" in sys.argv else WrittenByHand()
    print(f'The agent says: "{DRAFT}"')
    for title, decision in check_all(Checker.from_config(CONFIG_FILE, client)).items():
        print(f"\n{title}\n  {decision.action}: {decision.summary}")
        if decision.receipt:
            for line in decision.receipt.lines:
                proof = ", ".join(f"{c.field} {c.before} -> {c.after}" for c in line.changes)
                print(f"  receipt: {line.text} | {proof}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
