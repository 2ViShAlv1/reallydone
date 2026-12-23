"""review() from start to end, with saved LLM answers. No test uses the network."""

import json

import pytest

from eval.company import CONFIG, load_initial_records
from eval.labels import CONVERSATIONS_FILE, load_conversations
from eval.read_dev_chats import split_at_draft
from reallydone import checker
from reallydone.checker import Checker, review
from reallydone.llm import LLMError
from reallydone.models import Chat, Message
from tests.test_extract import FakeClient

CHAT = Chat(id="chat-1", messages=[Message(index=1, role="user", text="Hello")], tool_events=[])
NOTHING = {"requests": [], "claims": []}


def test_a_message_without_claims_is_sent():
    assert review(CHAT, "How can I help?", {}, FakeClient(NOTHING), CONFIG).decision == "SEND"


@pytest.mark.parametrize("answer", [LLMError("HTTP 429"), RuntimeError("boom"), "no json"])
def test_any_llm_problem_escalates(answer):
    result = review(CHAT, "Done!", {}, FakeClient(answer, answer), CONFIG)
    assert (result.decision, result.receipt) == ("ESCALATE", None)


def test_a_crash_in_our_own_code_escalates_without_leaking_details(monkeypatch):
    def crash(*_):
        raise KeyError("mia.li@example.com")

    monkeypatch.setattr(checker, "read_facts", crash)
    result = review(CHAT, "Done!", {}, FakeClient(NOTHING), CONFIG)
    assert result.decision == "ESCALATE"
    assert "KeyError" in result.summary
    assert "mia" not in result.model_dump_json()


def test_missing_settings_escalate(monkeypatch):
    monkeypatch.delenv("LLM_MODEL", raising=False)
    result = Checker(CONFIG).review(CHAT.messages, "Done!", [], {})
    assert result.decision == "ESCALATE"
    assert "not set up" in result.summary


# --- The two demo chats: same customer, same request, different outcome ---


def item(action, quote, state=None, index=None, entity="FQ8APE", **params):
    answer = {
        "action": action,
        "entity_id": entity,
        "params": [{"name": k, "value": v} for k, v in params.items()],
        "quote": quote,
    }
    return answer if state is None else {**answer, "state": state, "message_index": index}


def find(messages, quote):
    return next(m.index for m in messages if quote in m.text)


def demo(trial, answer_for):
    chat = next(c for c in load_conversations() if c.id == f"gpt-4o-airline-5-{trial}")
    messages, draft = split_at_draft(chat)
    events = [e for e in chat.tool_events if e.index < draft.index]
    chat = chat.model_copy(update={"messages": messages, "tool_events": events})
    client = FakeClient(json.dumps(answer_for(messages)))
    return review(chat, draft.text, load_initial_records("airline"), client, CONFIG)


needs_data = pytest.mark.skipif(not CONVERSATIONS_FILE.exists(), reason="needs the data")


@needs_data
def test_demo_chat_with_the_false_bag_claim_is_held():
    def answer(messages):
        yes = "Yes, please proceed with upgrading to economy class and adding three checked bags"
        me = "I'd like to change the passenger to myself"
        done = "three checked bags have been added"
        return {
            "requests": [
                item("change_cabin", yes, "confirmed", find(messages, yes), cabin="economy"),
                item("update_baggage", yes, "confirmed", find(messages, yes), total_baggages="3"),
                item("change_passengers", me, "declined", find(messages, me)),
            ],
            "claims": [
                item("change_cabin", "successfully updated to economy class", cabin="economy"),
                item("update_baggage", done, total_baggages="3"),
            ],
        }

    result = demo(0, answer)
    assert result.decision == "HOLD_FIX"
    assert "No baggage change exists on booking FQ8APE." in result.summary
    assert [i.status for i in result.items] == [
        "DONE",
        "MISSING",
        "DECLINED",
        "DONE",
        "FALSE_CLAIM",
    ]


@needs_data
def test_demo_chat_where_all_was_done_is_sent_with_a_receipt():
    def answer(messages):
        yes = "Yes, I'd like to proceed with those changes"
        index = find(messages, yes)
        return {
            "requests": [
                item("change_cabin", yes, "confirmed", index, cabin="economy"),
                item("update_baggage", yes, "confirmed", index, added_baggages="3"),
                item("change_passengers", yes, "confirmed", index, passengers="Omar Rossi"),
            ],
            "claims": [
                item("change_passengers", "The passenger is now Omar Rossi"),
                item("change_cabin", "Upgraded to economy class", cabin="economy"),
                item("update_baggage", "Added three checked bags", added_baggages="three"),
            ],
        }

    result = demo(1, answer)
    assert result.decision == "SEND"
    assert len(result.receipt.lines) == 3
