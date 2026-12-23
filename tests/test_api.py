"""The API with a fake LLM: what it accepts, what it refuses, and what it never says."""

import pytest
from fastapi.testclient import TestClient

from eval.company import CONFIG
from examples.airline_sandbox.sandbox import SCENARIOS, start, starting_records
from reallydone import api
from reallydone.checker import LLM_CALLS_PER_REVIEW, Checker, client_without_memory
from reallydone.llm import LLMError
from tests.test_extract import FakeClient

WEBSITE = {"Origin": "http://localhost:5173"}
NOTHING = {"requests": [], "claims": []}


def body(**changes):
    return {
        "messages": [{"index": 1, "role": "user", "text": "Hello"}],
        "draft_message": "How can I help?",
        "tool_events": [],
        "initial_records": {},
        **changes,
    }


def server(*answers, **options):
    return TestClient(api.create_app(Checker(CONFIG, FakeClient(*answers)), **options))


def test_health():
    assert server().get("/health").json() == {"status": "ok"}


def test_a_message_without_claims_is_sent():
    reply = server(NOTHING).post("/v1/review", json=body())
    assert (reply.status_code, reply.json()["decision"]) == (200, "SEND")


def test_a_false_bag_claim_is_held():
    run = start(SCENARIOS[0], "forget")
    bags = {
        "action": "update_baggage",
        "entity_id": "KTM204",
        "params": [{"name": "added_baggages", "value": "2"}],
    }
    upgrade = {"action": "change_cabin", "entity_id": "KTM204", "params": []}
    asked = {"state": "confirmed", "quote": "add 2 checked bags", "message_index": 1}
    answer = {
        "requests": [{**upgrade, **asked}, {**bags, **asked}],
        "claims": [{**bags, "quote": "I have added 2 checked bags to KTM204."}],
    }
    request = body(
        messages=[m.model_dump() for m in run.chat.messages],
        tool_events=[e.model_dump() for e in run.chat.tool_events],
        draft_message=run.draft,
        initial_records=starting_records(),
    )
    reply = server(answer).post("/v1/review", json=request).json()
    assert reply["decision"] == "HOLD_FIX"
    assert "No baggage change exists on booking KTM204." in reply["summary"]


def test_an_llm_error_escalates_and_hides_its_text():
    reply = server(LLMError("HTTP 503: secret details")).post("/v1/review", json=body())
    assert reply.json()["decision"] == "ESCALATE"
    assert "secret" not in reply.text and "503" not in reply.text


def test_missing_settings_escalate(monkeypatch):
    monkeypatch.delenv("LLM_MODEL", raising=False)
    reply = TestClient(api.create_app()).post("/v1/review", json=body())
    assert (reply.status_code, reply.json()["decision"]) == (200, "ESCALATE")


@pytest.mark.parametrize(
    "wrong",
    [
        {"draft_message": ""},
        {"draft_message": "x" * (api.MAX_DRAFT_LENGTH + 1)},
        {"messages": []},
        {"messages": [{"index": 1, "role": "user", "text": "Hi"}] * (api.MAX_MESSAGES + 1)},
        {"company": "bank"},
        {"reward": 1},
    ],
)
def test_a_wrong_request_is_refused_without_repeating_it(wrong):
    reply = server().post("/v1/review", json=body(**wrong))
    assert reply.status_code == 422
    assert next(iter(wrong)) in reply.json()["error"]
    assert "xxx" not in reply.text and "bank" not in reply.text


def test_no_json_is_refused():
    assert server().post("/v1/review", content=b"\xff{").status_code == 422


def test_a_huge_request_is_refused():
    big = body(messages=[{"index": 1, "role": "user", "text": "x" * api.MAX_BODY_BYTES}])
    assert server().post("/v1/review", json=big).status_code == 413


def test_a_crash_gives_a_plain_text(monkeypatch):
    def crash(*_):
        raise RuntimeError("mia.li@example.com")

    monkeypatch.setattr(api, "check", crash)
    reply = server().post("/v1/review", json=body(), headers=WEBSITE)
    assert reply.status_code == 500
    assert "mia" not in reply.text
    # Without this header the browser would hide even our plain text from the website.
    assert reply.headers["access-control-allow-origin"] == WEBSITE["Origin"]


def test_too_many_requests_have_to_wait():
    now = [0.0]
    client = server(*[NOTHING] * 5, per_caller=2, clock=lambda: now[0])
    codes = [client.post("/v1/review", json=body()).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    now[0] = api.WINDOW_SECONDS + 1
    assert client.post("/v1/review", json=body()).status_code == 200


def test_all_callers_together_have_a_limit_too():
    limit = api.RateLimit(per_caller=2, everyone=3, clock=lambda: 0.0)
    assert [limit.allows(name) for name in "aabbc"] == [True, True, True, False, False]


def test_only_our_website_may_call_from_a_browser():
    client = server()
    assert "access-control-allow-origin" in client.get("/health", headers=WEBSITE).headers
    other = client.get("/health", headers={"Origin": "https://other.example"})
    assert "access-control-allow-origin" not in other.headers


def test_the_api_saves_no_chats(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "some-model")
    client = client_without_memory()
    assert client.cache_dir is None
    assert client.settings.max_calls <= LLM_CALLS_PER_REVIEW
