"""The website data must be exactly what the code and results/ say, never typed by hand."""

import json

import pytest

from scripts import build_demo


def saved(name):
    return json.loads((build_demo.WEB_DATA_DIR / name).read_text("utf-8"))


def test_the_saved_sandbox_is_up_to_date():
    assert saved("sandbox.json") == build_demo.build_sandbox()


def test_the_saved_numbers_are_the_ones_in_results():
    assert saved("results.json") == build_demo.build_results()


@pytest.mark.parametrize(
    ("position", "decision", "status"),
    [(0, "HOLD_FIX", "FALSE_CLAIM"), (1, "SEND", "DONE"), (2, "HOLD_FIX", "WRONG_DETAILS")]
    + [(3, "ESCALATE", "MISSING")],
)
def test_the_demo_shows_every_kind_of_decision(position, decision, status):
    chat = saved("demo.json")["chats"][position]
    assert chat["id"] == build_demo.CHATS[position][0]
    assert chat["decision"] == decision
    assert status in [item["status"] for item in chat["items"]]
    assert (chat["receipt"] is not None) == (decision == "SEND")


def test_every_proof_points_to_a_line_in_the_log():
    for chat in saved("demo.json")["chats"]:
        lines = {line["index"] for line in chat["log"]}
        used = {item["evidence_event"] for item in chat["items"]} - {None}
        assert used <= lines


def test_the_website_data_holds_no_labels():
    for name in ("demo.json", "sandbox.json"):
        text = (build_demo.WEB_DATA_DIR / name).read_text("utf-8")
        assert not any(word in text for word in ("reward", "actions_match", "gold_writes"))
