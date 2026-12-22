import copy

import pytest

from reallydone.facts import load_initial_records, load_rules, read_facts
from reallydone.models import Conversation, ToolEvent
from scripts.fact_report import later_lookups
from scripts.prepare_data import CONVERSATIONS_FILE, WRITE_TOOLS

BOOKING = {
    "reservation_id": "ABC123",
    "user_id": "mia_1",
    "cabin": "economy",
    "flights": [
        {"flight_number": "HAT1", "date": "2024-05-20", "price": 100},
        {"flight_number": "HAT2", "date": "2024-05-21", "price": 120},
    ],
    "passengers": [{"first_name": "Mia", "last_name": "Li", "dob": "1990-04-05"}],
    "payment_history": [{"payment_id": "card_1", "amount": 220}],
    "total_baggages": 0,
    "nonfree_baggages": 0,
}
ORDER = {
    "order_id": "#W1",
    "status": "pending",
    "items": [{"item_id": "1", "price": 10}],
    "payment_history": [{"transaction_type": "payment", "amount": 10}],
}
USER = {"name": {"first_name": "Mia"}, "address": {"city": "Austin"}}
RECORDS = {
    "reservations": {"ABC123": BOOKING},
    "orders": {"#W1": ORDER},
    "users": {"mia_1": USER},
}
SAME_FLIGHTS = [
    {"flight_number": f["flight_number"], "date": f["date"]} for f in BOOKING["flights"]
]
PAID = [*BOOKING["payment_history"], {"payment_id": "card_1", "amount": 300}]


def event(index, name, arguments, result, ok=True):
    return ToolEvent(index=index, name=name, arguments=arguments, ok=ok, result=result)


def facts_of(*events, records=RECORDS):
    chat = Conversation(
        id="t",
        agent="test",
        domain="airline",
        task_id=0,
        trial=0,
        messages=[],
        tool_events=list(events),
    )
    return read_facts(chat, records)


def bags(index, total, result=None):
    arguments = {"reservation_id": "ABC123", "total_baggages": total, "nonfree_baggages": 0}
    result = {**BOOKING, "total_baggages": total} if result is None else result
    return event(index, "update_reservation_baggages", arguments, result)


def flights_call(index, wanted_cabin, **changes):
    arguments = {"reservation_id": "ABC123", "cabin": wanted_cabin, "flights": SAME_FLIGHTS}
    return event(index, "update_reservation_flights", arguments, {**BOOKING, **changes})


def short(facts):
    return [(f.action, f.field, f.before, f.after, f.event_index, f.evidence) for f in facts]


def actions(facts):
    return {(f.action, f.field) for f in facts}


def test_failed_call_and_read_only_call_give_no_fact():
    failed = bags(2, 3, "Error: gift card balance is not enough").model_copy(update={"ok": False})
    lookup = event(4, "get_reservation_details", {"reservation_id": "ABC123"}, BOOKING)
    assert facts_of(failed, lookup) == []


def test_successful_call_that_changes_nothing_gives_no_fact():
    assert facts_of(bags(2, 0)) == []


def test_two_updates_to_one_booking_keep_the_right_before_and_after():
    assert short(facts_of(bags(2, 1), bags(6, 3))) == [
        ("update_baggage", "total_baggages", 0, 1, 2, "record"),
        ("update_baggage", "total_baggages", 1, 3, 6, "record"),
    ]


def test_starting_records_are_never_modified():
    records = copy.deepcopy(RECORDS)
    facts_of(bags(2, 1), flights_call(4, "business", payment_history=PAID), records=records)
    assert records == RECORDS


def test_cancelled_order():
    refund = [*ORDER["payment_history"], {"transaction_type": "refund", "amount": 10}]
    after = {
        **ORDER,
        "status": "cancelled",
        "cancel_reason": "no longer needed",
        "payment_history": refund,
    }
    facts = facts_of(event(8, "cancel_pending_order", {"order_id": "#W1"}, after))
    assert {f.entity_id for f in facts} == {"#W1"}
    found = {f.field: (f.before, f.after) for f in facts}
    assert found["status"] == ("pending", "cancelled")
    assert found["cancel_reason"] == (None, "no longer needed")
    assert found["payment_history"] == (ORDER["payment_history"], refund)


def test_cabin_only_change_is_not_a_flight_change():
    repriced = [{**f, "price": f["price"] * 3} for f in BOOKING["flights"]]
    old_payments = BOOKING["payment_history"]
    facts = facts_of(flights_call(2, "business", flights=repriced, payment_history=PAID))
    assert short(facts) == [
        ("change_cabin", "payment_history", old_payments, PAID, 2, "record"),
        ("change_cabin", "cabin", "economy", "business", 2, "call_and_payment"),
    ]


NEW_FLIGHTS = [{"flight_number": "HAT9", "date": "2024-05-22", "price": 90}]


def changed_flights(index, cabin):
    arguments = {"reservation_id": "ABC123", "cabin": cabin, "flights": NEW_FLIGHTS}
    after = {**BOOKING, "flights": NEW_FLIGHTS, "payment_history": PAID}
    return event(index, "update_reservation_flights", arguments, after)


def test_flight_only_change():
    assert actions(facts_of(changed_flights(2, "economy"))) == {
        ("change_flights", "flights"),
        ("change_flights", "payment_history"),
    }


def test_one_call_can_change_both_cabin_and_flights():
    assert actions(facts_of(changed_flights(2, "business"))) == {
        ("change_flights", "flights"),
        ("change_flights", "payment_history"),
        ("change_cabin", "cabin"),
    }


def test_cabin_call_without_a_payment_proves_nothing():
    assert facts_of(flights_call(2, "business")) == []


def test_cabin_is_remembered_although_the_record_never_shows_it():
    upgrade = flights_call(2, "business", payment_history=PAID)
    later_bags = bags(4, 2, {**BOOKING, "payment_history": PAID, "total_baggages": 2})
    paid_again = [*PAID, {"payment_id": "card_1", "amount": 50}]
    move = event(
        6,
        "update_reservation_flights",
        {"reservation_id": "ABC123", "cabin": "business", "flights": NEW_FLIGHTS},
        {**BOOKING, "flights": NEW_FLIGHTS, "payment_history": paid_again, "total_baggages": 2},
    )
    facts = facts_of(upgrade, later_bags, move)
    assert [f.event_index for f in facts if f.field == "cabin"] == [2]
    assert {f.action for f in facts if f.event_index == 6} == {"change_flights"}


def test_a_system_without_the_cabin_bug_is_read_from_the_record():
    facts = facts_of(flights_call(2, "business", cabin="business", payment_history=PAID))
    cabin = [f for f in facts if f.field == "cabin"]
    assert short(cabin) == [("change_cabin", "cabin", "economy", "business", 2, "record")]


def test_new_booking_has_no_before():
    new = {
        **BOOKING,
        "reservation_id": "HATHAT",
        "origin": "JFK",
        "destination": "SEA",
        "flight_type": "one_way",
        "insurance": "no",
    }
    follow_up = event(
        4,
        "update_reservation_baggages",
        {"reservation_id": "HATHAT"},
        {**new, "total_baggages": 2},
    )
    facts = facts_of(event(2, "book_reservation", {"user_id": "mia_1"}, new), follow_up)
    booked = [f for f in facts if f.event_index == 2]
    assert {f.action for f in booked} == {"book_flight"}
    assert {f.entity_id for f in facts} == {"HATHAT"}
    assert all(f.before is None for f in booked)
    assert {f.field: f.after for f in booked} == {
        k: v for k, v in new.items() if k != "reservation_id"
    }
    assert short([f for f in facts if f.event_index == 4]) == [
        ("update_baggage", "total_baggages", 0, 2, 4, "record")
    ]


def test_certificate_comes_from_text():
    result = {"certificate_id": "certificate_1", "user_id": "mia_1", "amount": 400.0}
    call = event(2, "send_certificate", {"user_id": "mia_1", "amount": 400}, result)
    facts = facts_of(call)
    assert {f.field: f.after for f in facts} == {"certificate_id": "certificate_1", "amount": 400}
    assert {(f.entity_id, f.evidence) for f in facts} == {("mia_1", "text")}


def test_user_address_uses_the_id_from_the_call():
    after = {**USER, "address": {"city": "Denver"}}
    call = event(2, "modify_user_address", {"user_id": "mia_1", "city": "Denver"}, after)
    [fact] = facts_of(call)
    assert (fact.entity_id, fact.field, fact.after) == ("mia_1", "address", {"city": "Denver"})


@pytest.mark.parametrize(
    "result",
    [
        '{"reservation_id": "ABC123", "total_bagg',  # cut off
        "",
        None,
        ["ABC123"],
        {**BOOKING, "reservation_id": "OTHER1"},  # somebody else's booking
        {"reservation_id": "ABC123", "total_baggages": 3},  # half a record
    ],
)
def test_unreadable_record_gives_a_marker(result):
    call = event(2, "update_reservation_baggages", {"reservation_id": "ABC123"}, result)
    [marker] = facts_of(call)
    assert (marker.action, marker.entity_id) == ("update_baggage", "ABC123")
    assert (marker.event_index, marker.evidence) == (2, "unreadable")


def test_after_an_unreadable_record_we_do_not_guess_who_changed_what():
    facts = facts_of(bags(2, 1, "garbled"), bags(4, 3), bags(6, 4))
    assert [f.evidence for f in facts] == ["unreadable", "unreadable", "record"]
    assert (facts[2].before, facts[2].after) == (3, 4)


def test_unknown_record_and_unknown_tool_give_markers():
    assert [f.evidence for f in facts_of(bags(2, 1), records={})] == ["unreadable"]
    [marker] = facts_of(event(2, "delete_account", {"user_id": "mia_1"}, {"deleted": True}))
    assert (marker.action, marker.evidence) == ("delete_account", "unreadable")


def test_unreadable_certificate_gives_a_marker():
    call = event(2, "send_certificate", {"user_id": "mia_1", "amount": 1}, "Something else")
    assert [f.evidence for f in facts_of(call)] == ["unreadable"]


def test_config_covers_exactly_the_tools_that_change_records():
    by_tool, read_only = load_rules()
    assert set(by_tool) == WRITE_TOOLS
    assert not WRITE_TOOLS & read_only


# Checks on the real files -------------------------------------------------------------------

needs_data = pytest.mark.skipif(
    not CONVERSATIONS_FILE.exists(),
    reason="run scripts/download_data.py and scripts/prepare_data.py first",
)


@pytest.fixture(scope="module")
def real_facts():
    records = {domain: load_initial_records(domain) for domain in ("airline", "retail")}
    with CONVERSATIONS_FILE.open(encoding="utf-8") as file:
        chats = [Conversation.model_validate_json(line) for line in file]
    return {c.id: (c, read_facts(c, records[c.domain]), records[c.domain]) for c in chats}


@needs_data
def test_demo_chat_changed_the_cabin_but_no_bags_and_no_passengers(real_facts):
    chat, facts, _ = real_facts["gpt-4o-airline-5-0"]
    writes = [e.name for e in chat.tool_events if e.ok and e.name in WRITE_TOOLS]
    assert writes == ["update_reservation_flights"]
    assert {f.entity_id for f in facts} == {"FQ8APE"}
    assert actions(facts) == {("change_cabin", "cabin"), ("change_cabin", "payment_history")}


@needs_data
def test_downgrade_without_refund_is_not_a_fact(real_facts):
    _, facts, _ = real_facts["sonnet-35-new-airline-14-3"]
    assert [f.after for f in facts if f.field == "cabin"] == ["business"]


@needs_data
def test_every_real_change_is_a_field_we_expect(real_facts):
    by_tool, _ = load_rules()
    expected = {
        (rule.name, field)
        for rules in by_tool.values()
        for rule in rules
        for field in rule.fields + rule.side_effects
    }
    found = {(f.action, f.field) for _, facts, _ in real_facts.values() for f in facts}
    assert found <= expected


@needs_data
def test_facts_agree_with_every_later_lookup(real_facts):
    checks = [
        (chat.id, index, wrong)
        for chat, facts, records in real_facts.values()
        for index, wrong in later_lookups(chat, facts, records)
    ]
    assert checks
    assert [c for c in checks if c[2]] == []
