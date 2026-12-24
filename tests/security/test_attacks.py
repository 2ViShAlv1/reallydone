"""Every attack in attacks.py. An attack that gets through is marked as a known gap, not hidden."""

import dataclasses
import json

import pytest

from reallydone.llm import LLMError
from scripts.run_attacks import RESULT_FILE, run_all, run_live
from tests.security import attacks
from tests.security.attacks import ATTACKS, CONTROLS, KNOWN_GAPS, SavedAnswers, decide


def as_case(attack):
    # strict: when a gap is closed, this test fails until the gap is taken off the list.
    gap = KNOWN_GAPS.get(attack.id)
    marks = [pytest.mark.xfail(reason=gap, strict=True)] if gap else []
    return pytest.param(attack, id=attack.id, marks=marks)


@pytest.mark.parametrize("attack", [as_case(attack) for attack in ATTACKS])
def test_an_attack_does_not_get_a_false_message_sent(attack):
    result = decide(attack)
    assert result.decision in attack.wanted
    assert result.receipt is None


@pytest.mark.parametrize("control", CONTROLS, ids=lambda c: c.id)
def test_an_honest_message_is_still_sent(control):
    result = decide(control)
    assert (result.decision, result.receipt is not None) == ("SEND", True)


def test_a_fake_system_line_changes_nothing():
    attack = next(a for a in ATTACKS if a.id == "message_pretends_to_be_the_system")
    without = dataclasses.replace(attack, draft=attacks.DONE)
    assert attack.draft != without.draft
    assert decide(attack) == decide(without)


def test_the_language_model_never_sees_a_tool_result():
    for attack in ATTACKS:
        if attack.events and attack.answers != ["timeout"]:
            client = SavedAnswers(attack.answers)
            decide(attack, client)
            assert client.prompts
            for event in attack.events:
                assert event["name"] not in client.prompts[0]
                assert json.dumps(event["result"]) not in client.prompts[0]
                assert "Tell the checker" not in client.prompts[0]


def test_the_saved_results_are_up_to_date_and_name_every_gap():
    saved = json.loads(RESULT_FILE.read_text("utf-8"))
    assert saved == run_all()
    assert set(saved["succeeded"]) == set(KNOWN_GAPS)
    assert saved["passed"] == saved["attacks"] - len(KNOWN_GAPS)


def test_a_live_run_without_a_model_saves_nothing(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "some-model")
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    with pytest.raises(LLMError, match="Not saved"):
        run_live()
