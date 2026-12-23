"""Changes in words, as they stand on a receipt."""

import pytest

from reallydone.facts import load_rules
from reallydone.models import Fact
from reallydone.policy import load_policy
from reallydone.receipt import change_text


def text(field, before, after):
    return change_text(
        Fact(
            action="update_baggage",
            entity_id="ABC123",
            field=field,
            before=before,
            after=after,
            event_index=1,
            evidence="record",
        )
    )


OLD_PAYMENT = {"payment_id": "gift_card_1", "amount": 100}


@pytest.mark.parametrize(
    ("field", "before", "after", "expected"),
    [
        ("total_baggages", 0, 3, "checked bags: 0 -> 3"),
        ("status", None, "cancelled", "status: cancelled"),
        ("exchange_new_items", None, ["11", "22"], "new items: 11 + 22"),
        (
            "passengers",
            [{"first_name": "Mia", "last_name": "Li", "dob": "1990-01-01"}],
            [{"first_name": "Omar", "last_name": "Rossi", "dob": "1970-06-06"}],
            "passengers: Mia Li -> Omar Rossi",
        ),
        (
            "payment_history",
            [OLD_PAYMENT],
            [OLD_PAYMENT, {"payment_id": "gift_card_1", "amount": -20}],
            "payment: added -$20 gift_card_1",
        ),
        ("some_new_field", "a", "b", "some new field: a -> b"),
    ],
)
def test_change_text(field, before, after, expected):
    assert text(field, before, after) == expected


def test_every_field_of_every_action_has_a_name():
    rules = [rule for tool_rules in load_rules()[0].values() for rule in tool_rules]
    known = {field for rule in rules for field in rule.fields + rule.side_effects}
    # These appear only when a new booking is made, and their plain names are clear enough.
    plain = {"user_id", "origin", "destination", "flight_type", "insurance", "created_at"}
    assert known - plain == set(load_policy().fact_fields)
