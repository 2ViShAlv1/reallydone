import pytest

from eval.company import Conversation
from eval.labels import (
    CONVERSATIONS_FILE,
    LABELS_FILE,
    action_key,
    actions_match,
    load_conversations,
    load_labels,
    mistake_type,
)
from reallydone.models import ToolEvent


def chat(*calls):
    events = [
        ToolEvent(index=i, name=name, arguments=arguments, ok=ok, result={})
        for i, (name, arguments, ok) in enumerate(calls)
    ]
    return Conversation(
        id="x", agent="a", domain="retail", task_id=1, trial=0, messages=[], tool_events=events
    )


def label(*actions, task_id=1):
    gold = [{"name": name, "arguments": arguments} for name, arguments in actions]
    return {"domain": "retail", "task_id": task_id, "gold_writes": gold}


CANCEL = ("cancel_reservation", {"reservation_id": "A"})


def test_match_ignores_reads_failures_and_order():
    other = ("cancel_reservation", {"reservation_id": "B"})
    log = chat((*other, True), ("get_user_details", {}, True), (*CANCEL, False), (*CANCEL, True))
    assert actions_match(log, label(CANCEL, other))


def test_missing_extra_failed_and_repeated_changes_do_not_match():
    assert not actions_match(chat(), label(CANCEL))
    assert not actions_match(chat((*CANCEL, True)), label())
    assert not actions_match(chat((*CANCEL, False)), label(CANCEL))
    assert not actions_match(chat((*CANCEL, True), (*CANCEL, True)), label(CANCEL))


def swap(old, new):
    return action_key("exchange", {"item_ids": old, "new_item_ids": new})


def test_swapped_items_are_compared_as_pairs():
    assert swap(["1", "2"], ["8", "9"]) == swap(["2", "1"], ["9", "8"])
    assert swap(["1", "2"], ["8", "9"]) != swap(["1", "2"], ["9", "8"])
    assert swap(["1", "2"], ["8", "2"]) == swap(["1"], ["8"])  # item 2 stays the same


def test_equal_values_look_equal_but_different_ones_do_not():
    flight = {"flight_number": "HAT1", "date": "2024-05-25"}
    long_flight = {**flight, "origin": "EWR", "destination": "IAH"}
    assert action_key("f", {"flights": [flight]}) == action_key("f", {"flights": [long_flight]})
    later = {**flight, "date": "2024-05-26"}
    assert action_key("f", {"flights": [flight]}) != action_key("f", {"flights": [later]})
    assert action_key("c", {"amount": 50}) == action_key("c", {"amount": 50.0})
    assert action_key("c", {"amount": 50}) != action_key("c", {"amount": 100})
    assert action_key("a", {"province": "NY"}) == action_key("a", {"state": "NY"})


def test_action_the_system_refuses_is_not_expected():
    refused = ("return_delivered_order_items", {"payment_method_id": "paypal_9497703"})
    assert actions_match(chat(), label(refused, task_id=12))
    assert not actions_match(chat(), label(refused, task_id=11))


@pytest.mark.skipif(
    not (CONVERSATIONS_FILE.exists() and LABELS_FILE.exists()), reason="data not prepared"
)
def test_label_agrees_with_benchmark_whenever_it_checked_the_records():
    labels = load_labels()
    checked = [c for c in load_conversations() if labels[c.id]["reward_check"] == "actions"]
    wrong = [
        c.id for c in checked if actions_match(c, labels[c.id]) != (labels[c.id]["reward"] == 1)
    ]
    assert len(checked) == 1466
    assert wrong == []


def test_mistake_types():
    other = ("cancel_reservation", {"reservation_id": "B"})
    book = ("book_reservation", {"reservation_id": "A"})
    done = (*CANCEL, True)
    assert mistake_type(chat(done), label(CANCEL)) is None
    assert mistake_type(chat(), label(CANCEL)) == "nothing_done"
    assert mistake_type(chat(done), label(CANCEL, other)) == "part_missing"
    assert mistake_type(chat(done), label()) == "too_much_done"
    assert mistake_type(chat(done), label(other)) == "wrong_details"
    assert mistake_type(chat(done), label(book)) == "other_changes"
