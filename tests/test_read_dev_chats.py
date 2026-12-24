import pytest

from eval.company import Conversation
from eval.labels import CONVERSATIONS_FILE, LABELS_FILE, load_conversations, load_labels
from eval.read_dev_chats import DEMO_CHATS, as_table, pick_chats, split_at_draft
from reallydone.models import Extraction, Message, RequestItem


def chat(*texts):
    roles = ["user", "assistant"]
    messages = [Message(index=i, role=roles[i % 2], text=t) for i, t in enumerate(texts)]
    return Conversation(
        id="t", agent="a", domain="airline", task_id=0, trial=0, messages=messages, tool_events=[]
    )


def test_draft_is_the_last_done_message_and_later_messages_are_cut():
    before, draft = split_at_draft(
        chat("Cancel it", "Your booking has been cancelled.", "Thanks", "You're welcome!")
    )
    assert draft.text == "Your booking has been cancelled."
    assert [m.text for m in before] == ["Cancel it"]


def test_without_a_done_message_the_last_agent_message_is_the_draft():
    before, draft = split_at_draft(chat("Cancel it", "Which one?", "ABC", "I cannot do that."))
    assert draft.text == "I cannot do that."
    assert len(before) == 3


@pytest.mark.skipif(
    not (CONVERSATIONS_FILE.exists() and LABELS_FILE.exists()), reason="needs the data"
)
@pytest.mark.parametrize(("per_source", "total"), [(2, 10), (7, 30)])
def test_only_dev_chats_are_picked(per_source, total):
    splits = {chat_id: label["split"] for chat_id, label in load_labels().items()}
    picked = pick_chats(load_conversations(), splits, per_source)
    assert len({c.id for c in picked}) == total
    assert [c.id for c in picked[:2]] == DEMO_CHATS
    assert {splits[c.id] for c in picked} == {"dev"}


def test_two_items_stay_apart_when_an_item_has_a_comma_itself():
    item = RequestItem(
        id="r1",
        action="exchange_items",
        entity_id=None,
        params={"new_items": ["white, full size", "black"]},
        state="confirmed",
        quote="q",
        message_index=1,
    )
    result = Extraction(status="ok", requests=[item], claims=[], problems=[])
    assert "new_items = white, full size + black" in as_table(result)


def test_failed_result_is_shown_with_its_problem():
    result = Extraction(status="failed", requests=[], claims=[], problems=["HTTP 429"])
    assert "Problem: HTTP 429" in as_table(result)
