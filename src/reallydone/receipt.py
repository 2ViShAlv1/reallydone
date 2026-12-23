"""The proof that goes with a message: which real change stands behind each request."""

import hashlib
from typing import Any

from reallydone.models import Fact, MatchItem, Receipt, ReceiptLine
from reallydone.policy import load_policy


def make_receipt(conversation_id: str, draft: str, items: list[tuple[str, MatchItem]]) -> Receipt:
    """`items` holds each item with its description. Only what was really done gets a line."""
    lines = [
        ReceiptLine(
            text=text,
            changes=item.facts,
            not_compared=[f"{c.param}: {c.stated}" for c in item.checks if c.result == "unclear"],
        )
        for text, item in items
        if item.kind == "request" and item.status == "DONE"
    ]
    return Receipt(
        conversation_id=conversation_id,
        # A receipt belongs to one message. If the text changes, the number no longer fits.
        message_sha256=hashlib.sha256(draft.encode("utf-8")).hexdigest(),
        lines=lines,
    )


def change_text(fact: Fact) -> str:
    """One change in words, for example "checked bags: 0 -> 3"."""
    field = load_policy().fact_fields.get(fact.field)
    name = field.name if field else fact.field.replace("_", " ")
    show = field.show if field else []
    before, after = fact.before, fact.after
    if isinstance(before, list) and isinstance(after, list):
        added = [entry for entry in after if entry not in before]
        if all(entry in after for entry in before):  # nothing went away, so show only what is new
            return f"{name}: added {value_text(added, show)}"
    if before is None:
        return f"{name}: {value_text(after, show)}"
    return f"{name}: {value_text(before, show)} -> {value_text(after, show)}"


def value_text(value: Any, show: list[str]) -> str:
    if isinstance(value, list):
        return " + ".join(value_text(entry, show) for entry in value) or "none"
    if isinstance(value, dict):
        parts = [
            f"${value[key]}".replace("$-", "-$") if key == "amount" else str(value[key])
            for key in show or value
            if value.get(key) not in (None, "")
        ]
        return " ".join(parts)
    return str(value)
