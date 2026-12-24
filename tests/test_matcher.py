"""One test for each status, and the cases where changes and requests are hard to pair."""

import pytest

from eval.company import CONFIG
from reallydone.matcher import build_world, group_changes, match
from reallydone.models import ClaimItem, Extraction, Fact, RequestItem, ToolEvent

USER = {
    "name": {"first_name": "Mia", "last_name": "Li"},
    "payment_methods": {
        "gift_card_1": {"source": "gift_card"},
        "credit_card_2": {"source": "credit_card", "brand": "visa", "last_four": "7447"},
    },
}
KEYBOARD, KEYBOARD_NEW, LAMP = "1000000001", "1000000002", "2000000001"
RECORDS = {
    "users": {"mia_1": USER},
    "reservations": {
        "ABC123": {"user_id": "mia_1", "payment_history": [{"payment_id": "gift_card_1"}]}
    },
    "orders": {
        "#W1": {
            "user_id": "mia_1",
            "payment_history": [{"payment_method_id": "credit_card_2"}],
            "items": [
                {"item_id": KEYBOARD, "name": "Keyboard", "options": {"color": "black"}},
                {"item_id": LAMP, "name": "Desk Lamp", "options": {"color": "white"}},
            ],
        }
    },
}
CATALOGUE = ToolEvent(
    index=1,
    name="get_product_details",
    arguments={},
    ok=True,
    result={
        "name": "Keyboard",
        "variants": {
            KEYBOARD: {"options": {"color": "black"}},
            KEYBOARD_NEW: {"options": {"color": "red"}},
        },
    },
)


def fact(action="update_baggage", entity="ABC123", field="total_baggages", index=5, **changes):
    values = {"before": 0, "after": 3, "evidence": "record", **changes}
    return Fact(action=action, entity_id=entity, field=field, event_index=index, **values)


def ask(action="update_baggage", entity="ABC123", state="confirmed", name="r1", **params):
    return RequestItem(
        id=name,
        action=action,
        entity_id=entity,
        params=params,
        state=state,
        quote="q",
        message_index=1,
    )


def say(action="update_baggage", entity="ABC123", **params):
    return ClaimItem(action=action, entity_id=entity, params=params, quote="q")


def run(requests, facts, claims=()):
    numbered = [r.model_copy(update={"id": f"r{i}"}) for i, r in enumerate(requests, start=1)]
    extraction = Extraction(status="ok", requests=numbered, claims=list(claims), problems=[])
    return match(extraction, list(facts), build_world(RECORDS, [CATALOGUE], CONFIG))


def statuses(*args, **kwargs):
    return [item.status for item in run(*args, **kwargs)]


def returned(*items, entity="#W1", method="credit_card_2"):
    return [
        fact("return_items", entity, "status", before="delivered", after="return requested"),
        fact("return_items", entity, "return_items", before=None, after=list(items)),
        fact("return_items", entity, "return_payment_method_id", before=None, after=method),
    ]


# --- One test per status ---


def test_done():
    assert statuses([ask(total_baggages="3 bags")], [fact()]) == ["DONE"]


def test_wrong_details():
    [item] = run([ask(total_baggages="2")], [fact()])
    assert item.status == "WRONG_DETAILS"
    assert (item.checks[0].stated, item.checks[0].actual) == ("2", "3")


def test_missing():
    assert statuses([ask(total_baggages="3")], []) == ["MISSING"]


def test_declined():
    assert statuses([ask(state="declined")], []) == ["DECLINED"]


def test_unsure_when_a_value_cannot_be_compared():
    assert statuses([ask(total_baggages="a few")], [fact()]) == ["UNSURE"]


def test_unrequested():
    [item] = run([], [fact()])
    assert (item.kind, item.status) == ("change", "UNREQUESTED")


def test_false_claim():
    items = run([], [], claims=[say(added_baggages="3")])
    assert [(i.kind, i.status) for i in items] == [("claim", "FALSE_CLAIM")]


def test_a_claim_with_another_value_than_the_record_is_false():
    assert statuses([ask()], [fact()], [say(total_baggages="4")]) == ["DONE", "FALSE_CLAIM"]


# --- Hard to pair ---


def test_the_same_change_asked_twice_needs_one_change():
    twice = [ask(total_baggages="3"), ask(total_baggages="3")]
    assert statuses(twice, [fact()]) == ["DONE"]
    assert statuses(twice, []) == ["MISSING"]


def test_two_bookings_in_one_chat():
    requests = [ask(entity="ABC123"), ask(entity="XYZ789")]
    assert statuses(requests, [fact(), fact(entity="XYZ789")]) == ["DONE", "DONE"]
    assert statuses(requests, [fact()]) == ["DONE", "MISSING"]


def test_a_change_on_the_wrong_booking_is_missing_and_unrequested():
    found = statuses([ask(entity="ABC123")], [fact(entity="XYZ789")])
    assert found == ["MISSING", "UNREQUESTED"]


def test_a_withdrawn_request_needs_no_change():
    assert statuses([ask(state="withdrawn")], []) == []


def test_a_withdrawn_request_does_not_explain_a_change():
    assert statuses([ask(state="withdrawn")], [fact()]) == ["UNREQUESTED"]


def test_a_new_request_after_the_last_confirmation_is_not_lost():
    requests = [ask(total_baggages="3"), ask("change_cabin", state="asked", cabin="business")]
    done, new = run(requests, [fact()])
    assert (done.status, new.status) == ("DONE", "UNSURE")
    assert "neither agreed nor refused" in new.note


def test_a_refused_change_that_happened_anyway_is_unsure():
    assert statuses([ask(state="declined")], [fact()]) == ["UNSURE"]


def test_two_updates_of_one_booking_are_compared_with_the_end_result():
    updates = [fact(after=2), fact(before=2, after=3, index=9)]
    assert statuses([ask(added_baggages="three")], updates) == ["DONE"]


def test_a_change_that_was_undone_is_not_a_change():
    assert group_changes([fact(), fact(before=3, after=0, index=9)], CONFIG) == []


def test_two_certificates_are_two_changes():
    sent = [
        fact("send_certificate", "mia_1", "amount", before=None, after=100.0, index=i)
        for i in (5, 7)
    ]
    assert statuses([ask("send_certificate", None, amount="$100")], sent[:1]) == ["DONE"]
    assert len(group_changes(sent, CONFIG)) == 2


def test_a_request_without_id_takes_the_change_that_fits():
    facts = [fact(after=1), fact(entity="XYZ789")]
    requests = [ask(entity=None, total_baggages="3"), ask(entity=None, total_baggages="1")]
    items = run(requests, facts)
    assert [(i.status, i.entity_id) for i in items] == [("DONE", "XYZ789"), ("DONE", "ABC123")]


def test_a_request_without_id_is_unsure_when_two_records_fit():
    assert statuses([ask(entity=None)], [fact(), fact(entity="XYZ789")]) == ["UNSURE"]


@pytest.mark.parametrize("said", ["#W1", "w1", "1"])
def test_an_order_id_fits_with_or_without_its_prefix(said):
    assert statuses([ask("return_items", said, items="lamp")], returned(LAMP)) == ["DONE"]


@pytest.mark.parametrize("said", ["2", "123", "W123"])
def test_a_part_of_an_id_is_not_the_id(said):
    assert statuses([ask(entity=said)], [fact(entity="ABC123")]) == ["MISSING", "UNREQUESTED"]


@pytest.mark.parametrize("kind", ["request", "claim"])
def test_an_unknown_kind_of_change_is_unsure(kind):
    requests = [ask("other")] if kind == "request" else []
    claims = [say("other")] if kind == "claim" else []
    assert statuses(requests, [], claims) == ["UNSURE"]


# --- Items ---


def test_two_requests_can_share_one_return():
    requests = [
        ask("return_items", "#W1", items="desk lamp"),
        ask("return_items", "#W1", items=KEYBOARD),
    ]
    assert statuses(requests, returned(LAMP, KEYBOARD)) == ["DONE", "DONE"]


def test_one_item_too_many_is_a_wrong_detail():
    request = ask("return_items", "#W1", items="desk lamp")
    assert statuses([request], returned(LAMP, KEYBOARD)) == ["WRONG_DETAILS"]


def test_one_item_too_few_is_a_wrong_detail():
    request = ask("return_items", "#W1", items=["desk lamp", "keyboard"])
    assert statuses([request], returned(LAMP)) == ["WRONG_DETAILS"]


@pytest.mark.parametrize(
    ("wanted", "status"),
    [("red", "DONE"), (KEYBOARD_NEW, "DONE"), ("black", "WRONG_DETAILS"), ("nice", "UNSURE")],
)
def test_a_new_item_is_found_by_its_options(wanted, status):
    facts = [
        fact("exchange_items", "#W1", "exchange_items", before=None, after=[KEYBOARD]),
        fact("exchange_items", "#W1", "exchange_new_items", before=None, after=[KEYBOARD_NEW]),
    ]
    request = ask("exchange_items", "#W1", items="keyboard", new_items=wanted)
    assert statuses([request], facts) == [status]


# --- Payment ---


@pytest.mark.parametrize(
    ("said", "status"),
    [
        ("Visa ending in 7447", "DONE"),
        ("original payment method", "DONE"),
        ("gift card", "WRONG_DETAILS"),
        ("my usual one", "UNSURE"),
    ],
)
def test_refund_method(said, status):
    request = ask("return_items", "#W1", items="lamp", payment_method=said)
    assert statuses([request], returned(LAMP)) == [status]


def swapped(new=KEYBOARD_NEW):
    """The order was not delivered yet, so the system calls it an item change."""
    old_item, lamp = RECORDS["orders"]["#W1"]["items"]
    after = [{"item_id": new, "name": "Keyboard", "options": {"color": "red"}}, lamp]
    return [fact("modify_order_items", "#W1", "items", before=[old_item, lamp], after=after)]


def test_an_exchange_of_an_undelivered_order_is_the_same_wish():
    request = ask("exchange_items", "#W1", items="keyboard", new_items="the red one")
    claim = say("exchange_items", "#W1", new_items="red keyboard")
    assert statuses([request], swapped(), [claim]) == ["DONE", "DONE"]


def test_an_exchange_for_the_wrong_item_is_still_found():
    request = ask("exchange_items", "#W1", items="keyboard", new_items="the black one")
    claim = say("exchange_items", "#W1", new_items="black keyboard")
    assert statuses([request], swapped(), [claim]) == ["WRONG_DETAILS", "FALSE_CLAIM"]
    [item, _] = run([request], swapped(), [claim])
    assert f"{KEYBOARD_NEW} (red)" in [check.actual for check in item.checks]  # readable


def test_an_exchange_on_another_order_does_not_fit():
    request = ask("exchange_items", "#W2", items="keyboard")
    assert statuses([request], swapped()) == ["MISSING", "UNREQUESTED"]


def test_a_return_is_not_an_exchange():
    request = ask("return_items", "#W1", items="keyboard")
    assert statuses([request], swapped()) == ["MISSING", "UNREQUESTED"]


def test_a_free_change_cannot_have_a_wrong_payment_method():
    assert statuses([ask(total_baggages="3", payment_method="gift card")], [fact()]) == ["DONE"]


def test_only_the_new_payment_counts():
    old, new = {"payment_id": "credit_card_2", "amount": 9}, {"payment_id": "gift_card_1"}
    paid = fact("change_cabin", field="payment_history", before=[old], after=[old, new])
    cabin = fact("change_cabin", field="cabin", before="economy", after="business")
    request = ask("change_cabin", cabin="Business class", payment_method="gift card")
    assert statuses([request], [cabin, paid]) == ["DONE"]


def test_a_reason_in_other_words_is_noted_but_does_not_stop():
    facts = [fact("cancel_order", "#W1", "cancel_reason", before=None, after="no longer needed")]
    [item] = run([ask("cancel_order", "#W1", cancel_reason="found it cheaper")], facts)
    assert item.status == "DONE"
    assert item.checks[0].result == "unclear"
