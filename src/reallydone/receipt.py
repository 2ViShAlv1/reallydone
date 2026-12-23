"""The proof that goes with a message: which real change stands behind each request."""

import hashlib

from reallydone.models import MatchItem, Receipt, ReceiptLine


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
