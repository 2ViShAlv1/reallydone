import json

import pytest

from eval import hand_check, run_eval
from eval.company import Conversation
from eval.labels import CONVERSATIONS_FILE, LABELS_FILE, load_conversations, load_labels
from eval.problem_size import chat_said_done
from reallydone.llm import LLMError
from reallydone.models import Message

needs_data = pytest.mark.skipif(
    not (CONVERSATIONS_FILE.exists() and LABELS_FILE.exists()), reason="needs the data"
)


def chat():
    messages = [Message(index=0, role="user", text="Cancel it")]
    return Conversation(
        id="t",
        agent="a",
        domain="airline",
        task_id=0,
        trial=0,
        messages=messages,
        tool_events=[],
    )


class Client:
    """Answers like an empty extraction or a happy judge, or raises the given problem."""

    def __init__(self, problem=None):
        self.problem, self.asked = problem, 0

    def ask(self, system, prompt, schema, prompt_version):
        self.asked += 1
        if self.problem:
            raise LLMError(self.problem)
        if prompt_version.startswith("judge"):
            return json.dumps({"reasoning": "fine", "all_correct": True})
        return json.dumps({"requests": [], "claims": []})


@pytest.fixture(autouse=True)
def no_records(monkeypatch):
    monkeypatch.setattr(run_eval, "records_of", lambda domain: {})


def test_answers_keep_the_order_of_the_chats():
    cut = [(chat(), f"draft {i}") for i in range(5)]
    answers = run_eval.ask_all(cut, [Client(), Client()])
    assert [decision.decision for decision, _ in answers] == ["SEND"] * 5
    assert all(judged == {"stop": False, "reasoning": "fine"} for _, judged in answers)


@pytest.mark.parametrize(
    "problem",
    ["HTTP 429: quota", "HTTP 503: busy", "HTTP 400: bad key", "Connection problem: TimeoutError"]
    + ["Call limit of 25 per run reached", "The server did not answer with JSON"],
)
def test_an_outage_stops_the_run_and_is_never_a_result(problem):
    with pytest.raises(run_eval.Outage, match="0 of 2 chats are done"):
        run_eval.ask_all([(chat(), "a"), (chat(), "b")], [Client(problem)])


@pytest.mark.parametrize("problem", run_eval.BAD_ANSWERS)
def test_a_bad_answer_of_the_model_counts_as_a_stop_for_both(problem):
    [(decision, judged)] = run_eval.ask_all([(chat(), "a")], [Client(problem)])
    assert decision.decision == "ESCALATE"
    assert judged == {"stop": True, "reasoning": None}


def row(task, right, mistake, stop):
    names = [*run_eval.METHODS, "reallydone"]
    return {
        "domain": "retail",
        "task_id": task,
        "actions_match": right,
        "mistake": mistake,
        "decision": "HOLD_FIX" if stop else "SEND",
        "decision_fits_label": stop != right,
        "stops": {name: stop and name == "reallydone" for name in names},
    }


def test_compare_groups_by_company_and_mistake(monkeypatch):
    monkeypatch.setattr("eval.metrics.ROUNDS", 20)
    result = run_eval.compare(
        [row(1, False, "nothing_done", True), row(2, False, "part_missing", False)]
        + [row(3, True, None, False)]
    )
    ours = result["methods"]["reallydone"]
    assert (ours["all"]["stops"], ours["all"]["recall"]) == (1, 0.5)
    assert ours["retail"]["chats"] == 3
    assert ours["by_mistake"] == {
        "nothing_done": {"wrong_jobs": 1, "stopped": 1},
        "part_missing": {"wrong_jobs": 1, "stopped": 0},
    }
    assert result["methods"]["always_send"]["all"]["stops"] == 0
    assert result["reallydone_more_often_right_than"]["always_send"]["share_right"] > 0


def test_the_test_chats_cannot_be_chosen_twice(tmp_path, monkeypatch):
    file = tmp_path / "ids.json"
    file.write_text("{}")
    monkeypatch.setattr(run_eval, "IDS_FILE", file)
    assert run_eval.freeze() == 1
    assert file.read_text() == "{}"


def test_the_test_is_not_run_twice(tmp_path, monkeypatch, capsys):
    file = tmp_path / "eval.json"
    file.write_text("{}")
    monkeypatch.setattr(run_eval, "RESULT_FILE", file)
    monkeypatch.setattr("sys.argv", ["run_eval.py"])
    monkeypatch.setattr(run_eval.sys.stdout, "reconfigure", lambda **_: None, raising=False)
    assert run_eval.main() == 1
    assert "only once" in capsys.readouterr().out


@needs_data
def test_the_frozen_ids_are_the_ones_the_rule_gives():
    saved = json.loads(run_eval.IDS_FILE.read_text("utf-8"))
    chats, labels = load_conversations(), load_labels()
    assert saved == run_eval.choose_test_ids(chats, labels)
    ids = set(saved["ids"])
    assert len(ids) == 200
    assert set(saved["hand_check_ids"]) < ids
    assert {labels[i]["split"] for i in ids} == {"test"}
    assert all(chat_said_done(c) for c in chats if c.id in ids)


def test_hand_check_counts_agreement_and_wants_every_answer():
    rows = {
        "a": {"actions_match": True, "stops": {"reallydone": False}},
        "b": {"actions_match": False, "stops": {"reallydone": False}},
    }
    result = hand_check.compare({"a": "send", "b": "stop"}, rows)
    assert (result["agree_with_reallydone"], result["agree_with_label"]) == (1, 2)
    with pytest.raises(ValueError, match="b"):
        hand_check.compare({"a": "send", "b": ""}, rows)


def test_the_hand_check_sheet_shows_no_answer():
    text = hand_check.as_section(1, chat(), "Done!")
    assert "Cancel it" in text and "Done!" in text
    assert not any(word in text for word in ("SEND", "HOLD_FIX", "ESCALATE", "actions_match"))
