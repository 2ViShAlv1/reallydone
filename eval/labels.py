"""The main label: did the agent make exactly the correct changes?

Only code in eval/ may import this file or read data/labels/.
"""

import json
from collections import Counter
from pathlib import Path
from typing import Any

from reallydone.models import Conversation
from scripts.prepare_data import WRITE_TOOLS

ROOT = Path(__file__).resolve().parents[1]
CONVERSATIONS_FILE = ROOT / "data" / "processed" / "conversations.jsonl"
LABELS_FILE = ROOT / "data" / "labels" / "labels.jsonl"

# "Correct" actions that the system refuses, so doing them changes nothing. We leave them out.
# (domain, task, tool, payment method) -> why
REJECTED_GOLD = {
    ("retail", 12, "return_delivered_order_items", "paypal_9497703"): "not the original payment",
    ("retail", 13, "return_delivered_order_items", "paypal_9497703"): "not the original payment",
    ("retail", 64, "exchange_delivered_order_items", "paypal_1261484"): "order is still pending",
    ("retail", 106, "exchange_delivered_order_items", "gift_card_7245904"): "gift card too low",
}


def load_conversations(path: Path = CONVERSATIONS_FILE) -> list[Conversation]:
    with path.open(encoding="utf-8") as file:
        return [Conversation.model_validate_json(line) for line in file]


def load_labels(path: Path = LABELS_FILE) -> dict[str, dict[str, Any]]:
    with path.open(encoding="utf-8") as file:
        return {row["id"]: row for row in map(json.loads, file)}


def normalise(value: Any) -> Any:
    """Make equal values look equal: 50 and 50.0, and lists in any order."""
    if isinstance(value, dict):
        return {key: normalise(item) for key, item in value.items()}
    if isinstance(value, list):
        return sorted((normalise(item) for item in value), key=canonical)
    if isinstance(value, int | float) and not isinstance(value, bool):
        return float(value)
    return value.strip() if isinstance(value, str) else value


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True)


def action_key(name: str, arguments: dict[str, Any]) -> str:
    """One text per action, so that two equal actions give the same text."""
    arguments = dict(arguments)
    if "province" in arguments:  # the correct answer of retail task 34 uses the wrong field name
        arguments["state"] = arguments.pop("province")
    old, new = arguments.get("item_ids"), arguments.get("new_item_ids")
    if isinstance(old, list) and isinstance(new, list) and len(old) == len(new):
        # Old and new items belong together, so sort them as pairs and not as two lists.
        # Swapping an item for itself changes nothing, so leave those pairs out.
        del arguments["item_ids"], arguments["new_item_ids"]
        pairs = zip(old, new, strict=True)
        arguments["swaps"] = [{"old": a, "new": b} for a, b in pairs if a != b]
    if isinstance(flights := arguments.get("flights"), list):
        # Number and date identify a flight. Some agents also repeat its route or price.
        arguments["flights"] = [
            {key: flight.get(key) for key in ("flight_number", "date")} for flight in flights
        ]
    return canonical([name, normalise(arguments)])


def correct_actions(label: dict[str, Any]) -> Counter[str]:
    return Counter(
        action_key(action["name"], action["arguments"])
        for action in label["gold_writes"]
        if (
            label["domain"],
            label["task_id"],
            action["name"],
            action["arguments"].get("payment_method_id"),
        )
        not in REJECTED_GOLD
    )


def done_actions(conversation: Conversation) -> Counter[str]:
    return Counter(
        action_key(event.name, event.arguments)
        for event in conversation.tool_events
        if event.ok and event.name in WRITE_TOOLS
    )


def actions_match(conversation: Conversation, label: dict[str, Any]) -> bool:
    """True when the successful changes are exactly the correct ones, in any order."""
    return done_actions(conversation) == correct_actions(label)


def mistake_type(conversation: Conversation, label: dict[str, Any]) -> str | None:
    """What kind of wrong job this is, or None when the job was right."""
    done, correct = done_actions(conversation), correct_actions(label)
    if done == correct:
        return None
    if not done:
        return "nothing_done"
    if done < correct:
        return "part_missing"
    if done > correct:
        return "too_much_done"

    def tools(actions: Counter[str]) -> list[str]:
        return sorted(json.loads(action)[0] for action in actions.elements())

    return "wrong_details" if tools(done) == tools(correct) else "other_changes"
