from eval.check_dev_chats import as_row, count, until_draft
from reallydone.models import Conversation, Decision, Message, ToolEvent


def decision(name):
    return Decision(decision=name, summary="s", items=[], fix_for_agent=None, receipt=None)


def chat():
    messages = [
        Message(index=0, role="user", text="Cancel it"),
        Message(index=3, role="assistant", text="Your booking has been cancelled."),
        Message(index=4, role="user", text="Thanks"),
    ]
    events = [ToolEvent(index=i, name="think", arguments={}, ok=True, result="") for i in (1, 3, 5)]
    return Conversation(
        id="t",
        agent="a",
        domain="airline",
        task_id=0,
        trial=0,
        messages=messages,
        tool_events=events,
    )


def test_the_checker_sees_nothing_from_after_the_draft():
    before, draft = until_draft(chat())
    assert draft == "Your booking has been cancelled."
    assert [m.index for m in before.messages] == [0]
    assert [e.index for e in before.tool_events] == [1]


def test_counts():
    cases = [("SEND", True), ("SEND", False), ("HOLD_FIX", False), ("ESCALATE", True)]
    counts = count([as_row(chat(), decision(name), label) for name, label in cases])
    assert counts["wrong_jobs"] == 2
    assert counts["SEND"] == {"chats": 2, "right": 1, "share_right": 0.5}
    assert counts["HOLD_FIX"]["right"] == 1
    assert counts["ESCALATE"]["right"] == 0
    assert counts["share_of_wrong_jobs_stopped"] == 0.5


def test_holds_for_a_refusal_are_counted_apart():
    rows = [as_row(chat(), decision("HOLD_FIX"), False) for _ in range(2)]
    rows[0]["statuses"], rows[1]["statuses"] = ["DONE", "DECLINED"], ["DECLINED", "MISSING"]
    assert count(rows)["holds_only_for_an_unmentioned_refusal"] == {"chats": 1, "right": 1}


def test_no_chats_give_no_share():
    assert count([])["SEND"]["share_right"] is None
