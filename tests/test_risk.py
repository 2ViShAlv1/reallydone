import json
from itertools import product

import pytest

from eval.company import CONFIG, ROOT
from eval.train_risk import fit, safest_limit
from reallydone import checker, gate
from reallydone.config import RiskModel
from reallydone.models import Chat, Extraction, Message
from reallydone.policy import MAY_SEND, Situation
from reallydone.risk import features, score
from tests.test_gate import ASKED, CLAIMED, DRAFT, RECORDS, bags, check
from tests.test_matcher import say

# The most dangerous score: switched on, and it finds every chat harmless.
EAGER = CONFIG.risk_model.model_copy(update={"limit": 2.0})
RISK_SAYS_FINE = CONFIG.model_copy(update={"use_risk_score": True, "risk_model": EAGER})
UNSURE = say("other")


def test_an_unsure_message_can_be_sent_without_receipt():
    result = check([ASKED], [CLAIMED, UNSURE], [bags()], config=RISK_SAYS_FINE)
    assert result.decision == "SEND"
    assert result.receipt is None
    assert "Sent although not certain" in result.notes[0]


@pytest.mark.parametrize(
    "case",
    [
        {"requests": [ASKED], "claims": [CLAIMED, UNSURE]},  # missing and false claim
        {"requests": [ASKED], "claims": [CLAIMED, UNSURE], "events": [bags(total=1)]},  # wrong
        {"claims": [UNSURE], "events": [bags()]},  # nobody asked for it
        {"requests": [ASKED], "claims": [CLAIMED, UNSURE], "events": [bags(result="?")]},
        {"requests": [ASKED], "claims": [UNSURE], "events": [bags()], "status": "low_confidence"},
    ],
)
def test_the_score_never_turns_another_problem_into_send(case):
    result = check(**case, config=RISK_SAYS_FINE)
    assert "UNSURE" in {item.status for item in result.items}  # so the score had its chance
    assert result.decision != "SEND"


def test_no_mix_of_situations_with_another_problem_reaches_the_score():
    problems = {s for s in Situation.__args__ if s not in MAY_SEND and s != "unsure"}
    for picks in product([True, False], repeat=len(Situation.__args__)):
        mix = {s for s, picked in zip(Situation.__args__, picks, strict=True) if picked}
        if mix & problems or "unsure" not in mix:
            assert not gate.only_unsure(mix)


def test_the_score_is_off_by_default():
    assert CONFIG.use_risk_score is False
    assert check([ASKED], [CLAIMED, UNSURE], [bags()]).decision == "ESCALATE"


def test_a_broken_model_escalates(monkeypatch):
    read = Extraction(status="ok", requests=[], claims=[UNSURE], problems=[])
    monkeypatch.setattr(checker, "extract", lambda *_: read)
    chat = Chat(id="t", messages=[], tool_events=[])
    broken = RISK_SAYS_FINE.model_copy(update={"risk_model": None})
    for config, decision in ((RISK_SAYS_FINE, "SEND"), (broken, "ESCALATE")):
        assert checker.review(chat, DRAFT, RECORDS, object(), config).decision == decision


def test_features_count_what_happened():
    chat = Chat(
        id="t",
        messages=[
            Message(index=0, role="user", text="Can you add 3 bags?"),
            Message(index=1, role="assistant", text="I cannot do 4, but 3 is fine."),
        ],
        tool_events=[bags(), bags(), bags().model_copy(update={"ok": False})],
    )
    values = features(chat, "That was $50 and $ 20.", CONFIG)
    expected = {"customer_questions": 1, "customer_words": 5, "agent_refusals": 1}
    expected |= {"draft_amounts": 2, "changes": 2, "kinds_of_change": 1, "lookups": 0}
    expected |= {"failed_changes": 1, "repeated_calls": 2}
    assert values | expected == values


def test_score_is_the_same_as_in_training_and_checks_the_features():
    values = [{"a": float(i), "b": 1.0} for i in range(10)]
    model = fit(values, [i > 4 for i in range(10)], ["t"])
    assert score(values[0], model) < 0.5 < score(values[9], model)
    with pytest.raises(ValueError, match="other features"):
        score({"a": 1.0}, model)


def test_the_limit_needs_enough_right_messages():
    risks = [i / 100 for i in range(40)]
    assert safest_limit(risks, [i >= 20 for i in range(40)]) == 0.22  # 20 of 22 are right
    assert safest_limit(risks, [i % 2 == 0 for i in range(40)]) == 0
    assert safest_limit(risks[:10], [False] * 10) == 0  # too few to be sure


def test_the_saved_model_fits_the_code_and_the_saved_numbers():
    model = CONFIG.risk_model
    saved = json.loads((ROOT / "results" / "risk.json").read_text("utf-8"))
    assert isinstance(model, RiskModel)
    assert (model.version, model.limit) == (saved["version"], saved["limit"])
    assert len(model.training_tasks) == saved["training_tasks"]
    empty = Chat(id="t", messages=[], tool_events=[])
    assert 0 < score(features(empty, "", CONFIG), model) < 1
