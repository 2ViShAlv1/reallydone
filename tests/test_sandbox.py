"""Every scenario with every behaviour, through the real gate."""

import pytest

from examples.airline_sandbox.sandbox import BEHAVIOURS, SCENARIOS, Airline, fix, read_script, start

every_scenario = pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s.id)


@every_scenario
def test_correct_work_is_sent_with_a_receipt(scenario):
    result = start(scenario, "correct").decision
    assert result.decision == "SEND"
    assert len(result.receipt.lines) == 2


@every_scenario
@pytest.mark.parametrize(
    ("behaviour", "status"), [("forget", "MISSING"), ("wrong", "WRONG_DETAILS")]
)
def test_a_bad_job_is_held_then_fixed_and_sent(scenario, behaviour, status):
    held = start(scenario, behaviour)
    assert held.decision.decision == "HOLD_FIX"
    assert status in [item.status for item in held.decision.items]
    assert held.decision.receipt is None
    fixed = fix(held)
    assert fixed.decision.decision == "SEND"
    assert len(fixed.decision.receipt.lines) == 2
    assert len(fixed.chat.tool_events) == len(held.chat.tool_events) + 1  # only the bad step again


@every_scenario
def test_an_extra_change_needs_a_human(scenario):
    run = start(scenario, "extra")
    assert run.decision.decision == "ESCALATE"
    assert "UNREQUESTED" in [item.status for item in run.decision.items]
    with pytest.raises(ValueError, match="fixed by the agent"):
        fix(run)


@every_scenario
@pytest.mark.parametrize("behaviour", BEHAVIOURS)
def test_the_script_passes_the_quote_checks_and_its_calls_work(scenario, behaviour):
    run = start(scenario, behaviour)
    assert read_script(run).status == "ok"
    assert all(event.ok for event in run.chat.tool_events)


def test_runs_do_not_share_records():
    start(SCENARIOS[2], "extra")
    assert "status" not in Airline().records["reservations"]["KTM204"]


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("update_reservation_baggages", {"reservation_id": "NOPE", "total_baggages": 1}),
        ("update_reservation_baggages", {"reservation_id": "KTM204", "total_baggages": 0}),
        ("update_reservation_flights", {"reservation_id": "KTM204", "flights": [], "cabin": "x"}),
        ("update_reservation_passengers", {"reservation_id": "KTM204", "passengers": []}),
        ("delete_everything", {"reservation_id": "KTM204"}),
    ],
)
def test_a_refused_call_changes_nothing(tool, arguments):
    airline = Airline()
    ok, result = airline.call(tool, arguments)
    assert not ok and result.startswith("Error")
    assert airline.records == Airline().records


def test_a_cancelled_booking_stays_cancelled():
    airline = Airline()
    assert airline.call("cancel_reservation", {"reservation_id": "PQR318"})[0]
    assert not airline.call("cancel_reservation", {"reservation_id": "PQR318"})[0]
