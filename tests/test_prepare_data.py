import json
from collections import Counter, defaultdict

import pytest
from pydantic import ValidationError

from reallydone.models import Conversation
from scripts.prepare_data import (
    CONVERSATIONS_FILE,
    LABELS_FILE,
    RAW_DIR,
    SOURCES,
    build_conversation,
    parse_result,
    split_tasks,
    visible_text,
)

needs_data = pytest.mark.skipif(
    not (CONVERSATIONS_FILE.exists() and LABELS_FILE.exists()),
    reason="run scripts/download_data.py and scripts/prepare_data.py first",
)
FORBIDDEN_FIELDS = {"reward", "info", "task", "instruction", "actions", "outputs", "gold_writes"}


def raw_chat(arguments, result='{"status": "cancelled"}', content=None):
    call = {"id": "c1", "function": {"name": "cancel_reservation", "arguments": arguments}}
    return {
        "task_id": 1,
        "trial": 0,
        "reward": 0.0,
        "info": {"task": {"instruction": "SECRET", "actions": []}},
        "traj": [
            {"role": "system", "content": "policy"},
            {"role": "user", "content": "Please cancel ABC"},
            {"role": "assistant", "content": content, "tool_calls": [call]},
            {"role": "tool", "tool_call_id": "c1", "name": "cancel_reservation", "content": result},
        ],
    }


@pytest.mark.parametrize("arguments", ['{"reservation_id": "ABC"}', {"reservation_id": "ABC"}])
def test_both_argument_formats_give_the_same_event(arguments):
    event = build_conversation(raw_chat(arguments), "gpt-4o", "airline").tool_events[0]
    assert event.arguments == {"reservation_id": "ABC"}
    assert event.ok
    assert event.result == {"status": "cancelled"}


def test_error_answer_is_not_a_success():
    chat = build_conversation(raw_chat({}, "Error: order not found"), "gpt-4o", "airline")
    assert not chat.tool_events[0].ok
    assert chat.tool_events[0].result == "Error: order not found"


def test_reused_call_ids_keep_their_own_answers():
    raw = raw_chat({"reservation_id": "ABC"})
    second = raw_chat({"reservation_id": "XYZ"}, "Error: reservation not found")["traj"][2:]
    raw["traj"] += second  # same id "c1", as in the Sonnet logs
    events = build_conversation(raw, "sonnet-35-new", "airline").tool_events
    assert [event.ok for event in events] == [True, False]


def test_missing_answer_is_an_error_not_a_guess():
    raw = raw_chat({})
    raw["traj"][3]["tool_call_id"] = "other"
    with pytest.raises(ValueError, match="No answer found"):
        build_conversation(raw, "gpt-4o", "airline")


def test_hidden_text_never_reaches_the_conversation():
    chat = build_conversation(raw_chat({}), "gpt-4o", "airline")
    assert "SECRET" not in chat.model_dump_json()
    assert "policy" not in chat.model_dump_json()


def test_models_reject_label_fields():
    chat = build_conversation(raw_chat({}), "gpt-4o", "airline").model_dump()
    with pytest.raises(ValidationError):
        Conversation.model_validate({**chat, "reward": 1.0})


def test_visible_text_removes_what_customers_never_see():
    tag = "function_calls"
    assert visible_text(f"Let me check.\n<{tag}>\n<x>y</x>\n</{tag}>") == "Let me check."
    assert visible_text(f"Hi <{tag}>cut off") == "Hi"
    assert visible_text("Thanks! ###STOP###") == "Thanks!"
    assert visible_text(None) == ""


def test_certificate_sentence_is_read():
    text = "Certificate certificate_1 added to user mei_1 with amount 400."
    expected = {"certificate_id": "certificate_1", "user_id": "mei_1", "amount": 400.0}
    assert parse_result("send_certificate", text) == expected
    assert parse_result("send_certificate", "Something else") == "Something else"


def test_split_keeps_customers_together_and_is_repeatable():
    customers = {("retail", i): f"customer_{i // 3}" for i in range(90)}
    customers |= {("airline", i): f"flyer_{i}" for i in range(40)}
    customers["airline", 5] = "omar_rossi_1241"
    splits = split_tasks(customers)
    assert splits == split_tasks(customers)
    assert set(splits) == set(customers)
    assert splits["airline", 5] == "dev"
    seen = defaultdict(set)
    for key, customer in customers.items():
        seen[key[0], customer].add(splits[key])
    assert all(len(found) == 1 for found in seen.values())
    for domain, total in (("retail", 90), ("airline", 40)):
        sizes = Counter(split for key, split in splits.items() if key[0] == domain)
        assert abs(sizes["train"] / total - 0.60) < 0.05
        assert abs(sizes["test"] / total - 0.25) < 0.05


# Checks on the real files -------------------------------------------------------------------


def all_keys(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from all_keys(item)
    elif isinstance(value, list):
        for item in value:
            yield from all_keys(item)


def read_rows(path):
    with path.open(encoding="utf-8") as file:
        return [json.loads(line) for line in file]


@needs_data
def test_processed_data_has_no_label_fields():
    found = Counter(key for row in read_rows(CONVERSATIONS_FILE) for key in all_keys(row))
    assert found["messages"] == 1980
    assert not FORBIDDEN_FIELDS & set(found)


@needs_data
def test_processed_data_has_no_hidden_instructions():
    instructions = {
        raw["info"]["task"]["instruction"]
        for agent, domain in SOURCES
        for raw in json.loads((RAW_DIR / f"{agent}-{domain}.json").read_text("utf-8"))
    }
    text = CONVERSATIONS_FILE.read_text("utf-8")
    assert len(instructions) > 100
    assert not [i for i in instructions if json.dumps(i, ensure_ascii=False)[1:-1] in text]


@needs_data
def test_no_task_or_customer_is_in_two_splits():
    labels = read_rows(LABELS_FILE)
    customers = {
        (domain, raw["task_id"]): raw["info"]["task"]["user_id"]
        for agent, domain in SOURCES
        for raw in json.loads((RAW_DIR / f"{agent}-{domain}.json").read_text("utf-8"))
    }
    by_task, by_customer = defaultdict(set), defaultdict(set)
    for label in labels:
        key = (label["domain"], label["task_id"])
        by_task[key].add(label["split"])
        by_customer[key[0], customers[key]].add(label["split"])
    assert len(labels) == 1980
    assert len(by_task) == 165
    assert all(len(splits) == 1 for splits in by_task.values())
    assert all(len(splits) == 1 for splits in by_customer.values())
    assert by_task["airline", 5] == {"dev"}


@needs_data
def test_ids_join_one_to_one():
    chats = [row["id"] for row in read_rows(CONVERSATIONS_FILE)]
    assert chats == [row["id"] for row in read_rows(LABELS_FILE)]
    assert len(set(chats)) == len(chats)
