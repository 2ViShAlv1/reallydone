import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from reallydone import llm
from reallydone.llm import LLMClient, LLMError, Settings, load_settings

SCHEMA = {"type": "object"}
KEY = "secret-key-123"


def settings(**changes):
    values = {
        "provider": "gemini",
        "model": "test-model",
        "api_key": KEY,
        "base_url": "https://example.test/v1",
        **changes,
    }
    return Settings(**values)


def gemini_reply(text='{"a": 1}', finish="STOP", parts=None):
    parts = parts or [{"text": text}]
    return (
        200,
        {},
        json.dumps({"candidates": [{"content": {"parts": parts}, "finishReason": finish}]}),
    )


def openai_reply(content='{"a": 1}', finish="stop", **message):
    choice = {"message": {"content": content, **message}, "finish_reason": finish}
    return 200, {}, json.dumps({"choices": [choice]})


class FakeServer:
    """Gives the saved replies in order. An exception in the list is raised."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []

    def __call__(self, url, headers, body):
        self.requests.append((url, headers, body))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def client(tmp_path, server, waits=None, **changes):
    waits = waits if waits is not None else []
    return LLMClient(settings(**changes), tmp_path / "cache", send=server, sleep=waits.append)


def ask(c, prompt="hello", version="1"):
    return c.ask("system", prompt, SCHEMA, version)


def test_gemini_request_and_answer(tmp_path):
    thought = {"text": "thinking...", "thought": True}
    server = FakeServer(gemini_reply(parts=[thought, {"text": '{"a":'}, {"text": " 1}"}]))
    assert ask(client(tmp_path, server)) == '{"a": 1}'
    url, headers, body = server.requests[0]
    assert url == "https://example.test/v1/models/test-model:generateContent"
    assert headers["x-goog-api-key"] == KEY and KEY not in url
    assert body["systemInstruction"] == {"parts": [{"text": "system"}]}
    assert body["generationConfig"]["temperature"] == 0
    text_format = {"mimeType": "APPLICATION_JSON", "schema": SCHEMA}
    assert body["generationConfig"]["responseFormat"] == {"text": text_format}
    assert "thinkingConfig" not in body["generationConfig"]


def test_thinking_level_is_sent_to_gemini(tmp_path):
    server = FakeServer(gemini_reply())
    ask(client(tmp_path, server, thinking="medium"))
    config = server.requests[0][2]["generationConfig"]
    assert config["thinkingConfig"] == {"thinkingLevel": "MEDIUM"}


def test_openai_request_and_answer(tmp_path):
    server = FakeServer(openai_reply())
    assert ask(client(tmp_path, server, provider="openai")) == '{"a": 1}'
    url, headers, body = server.requests[0]
    assert url == "https://example.test/v1/chat/completions"
    assert headers["Authorization"] == f"Bearer {KEY}"
    assert body["temperature"] == 0
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["response_format"]["json_schema"]["schema"] == SCHEMA


def test_object_mode_shows_the_schema_in_the_prompt(tmp_path):
    server = FakeServer(openai_reply())
    ask(client(tmp_path, server, provider="openai", json_mode="object"))
    body = server.requests[0][2]
    assert body["response_format"] == {"type": "json_object"}
    assert json.dumps(SCHEMA) in body["messages"][0]["content"]


def test_same_question_is_answered_from_disk_also_in_a_new_run(tmp_path):
    ask(client(tmp_path, FakeServer(gemini_reply())))
    second = client(tmp_path, FakeServer())  # has no reply to give, so a call would crash
    assert ask(second) == '{"a": 1}'
    assert (second.calls, second.cache_hits) == (0, 1)


def test_other_prompt_version_or_model_is_a_new_question(tmp_path):
    ask(client(tmp_path, FakeServer(gemini_reply())))
    for c, question in [
        (client(tmp_path, FakeServer(gemini_reply("new"))), {"prompt": "other"}),
        (client(tmp_path, FakeServer(gemini_reply("new"))), {"version": "2"}),
        (client(tmp_path, FakeServer(gemini_reply("new")), model="other"), {}),
        (client(tmp_path, FakeServer(gemini_reply("new")), thinking="high"), {}),
    ]:
        assert ask(c, **question) == "new"


def test_damaged_cache_file_is_asked_again(tmp_path):
    ask(client(tmp_path, FakeServer(gemini_reply())))
    file = next((tmp_path / "cache").glob("*.json"))
    file.write_text('{"answ', "utf-8")
    assert ask(client(tmp_path, FakeServer(gemini_reply("again")))) == "again"


def test_the_key_is_never_written_or_shown(tmp_path):
    ask(client(tmp_path, FakeServer(gemini_reply())))
    assert all(KEY not in f.read_text("utf-8") for f in (tmp_path / "cache").iterdir())
    assert KEY not in repr(settings())


def test_waits_longer_each_time_when_busy(tmp_path):
    waits = []
    server = FakeServer((429, {}, "busy"), TimeoutError(), (503, {}, "down"), gemini_reply())
    c = client(tmp_path, server, waits)
    assert ask(c) == '{"a": 1}'
    assert [int(w) for w in waits] == [2, 4, 8]
    assert c.calls == 4  # repeated requests count too


def test_follows_retry_after_but_not_for_hours(tmp_path):
    waits = []
    ask(client(tmp_path, FakeServer((429, {"Retry-After": "20"}, ""), gemini_reply()), waits))
    assert int(waits[0]) == 20
    server = FakeServer((429, {"Retry-After": "7200"}, "daily limit"))
    with pytest.raises(LLMError, match="daily limit"):
        ask(client(tmp_path, server), "other")


def test_gives_up_when_the_server_stays_busy(tmp_path):
    server = FakeServer(*[(429, {}, "busy")] * 6)
    with pytest.raises(LLMError, match="429"):
        ask(client(tmp_path, server))
    assert server.replies == []


def test_wrong_key_is_not_repeated(tmp_path):
    c = client(tmp_path, FakeServer((401, {}, "bad key")))
    with pytest.raises(LLMError, match="401"):
        ask(c)
    assert c.calls == 1


def test_wrong_address_is_a_clear_error_and_not_repeated(tmp_path):
    c = client(tmp_path, llm.send_http, base_url="not-an-address")
    with pytest.raises(LLMError, match="Request not possible"):
        ask(c)
    assert c.calls == 1


def test_reply_that_is_not_text_is_a_clear_error(tmp_path):
    garbled = UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")
    with pytest.raises(LLMError, match="Request not possible"):
        ask(client(tmp_path, FakeServer(garbled)))


def test_cache_folder_that_cannot_be_used_is_a_clear_error(tmp_path):
    (tmp_path / "cache").write_text("a file, not a folder", "utf-8")
    with pytest.raises(LLMError, match="Cannot save"):
        ask(client(tmp_path, FakeServer(gemini_reply())))


def test_hard_cap_on_calls(tmp_path):
    server = FakeServer((429, {}, ""), (429, {}, ""), gemini_reply())
    with pytest.raises(LLMError, match="limit of 2"):
        ask(client(tmp_path, server, max_calls=2))
    assert len(server.requests) == 2


@pytest.mark.parametrize(
    "provider, reply",
    [
        ("gemini", gemini_reply(finish="MAX_TOKENS")),
        ("gemini", gemini_reply(finish="SAFETY")),
        ("gemini", (200, {}, '{"promptFeedback": {"blockReason": "OTHER"}}')),
        ("gemini", (200, {}, "{}")),
        ("gemini", (200, {}, "[]")),
        ("gemini", (200, {}, "<html>")),
        ("openai", openai_reply(finish="length")),
        ("openai", openai_reply(refusal="no")),
        ("openai", openai_reply(content=None)),
        ("openai", (200, {}, '{"choices": []}')),
    ],
)
def test_unusable_answers_raise_and_are_not_saved(tmp_path, provider, reply):
    with pytest.raises(LLMError):
        ask(client(tmp_path, FakeServer(reply), provider=provider))
    assert not list(tmp_path.rglob("*.json"))


def test_settings_from_environment():
    loaded = load_settings({"LLM_MODEL": "m", "LLM_API_KEY": "k", "LLM_BASE_URL": ""})
    assert (loaded.provider, loaded.max_calls) == ("gemini", 100)
    assert loaded.base_url == llm.DEFAULT_URLS["gemini"]
    assert loaded.thinking == ""
    assert load_settings({"LLM_MODEL": "m", "LLM_THINKING": "low"}).thinking == "low"


@pytest.mark.parametrize(
    "env",
    [
        {},
        {"LLM_MODEL": "m", "LLM_PROVIDER": "unknown"},
        {"LLM_MODEL": "m", "LLM_MAX_CALLS_PER_RUN": "many"},
        {"LLM_MODEL": "m", "LLM_JSON_MODE": "xml"},
        {"LLM_MODEL": "m", "LLM_THINKING": "a lot"},
        {"LLM_MODEL": "m", "LLM_THINKING": "low", "LLM_PROVIDER": "openai"},
    ],
)
def test_wrong_settings_are_refused(env):
    with pytest.raises(LLMError):
        load_settings(env)


def test_gemini_without_key_makes_no_call(tmp_path):
    server = FakeServer()
    with pytest.raises(LLMError, match="LLM_API_KEY"):
        ask(client(tmp_path, server, api_key=""))
    assert server.requests == []


class LocalServer(BaseHTTPRequestHandler):
    """A real server on this computer: the first request is refused, the second is answered."""

    seen = []

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.seen.append((self.path, self.headers["Authorization"], json.loads(body)["model"]))
        status, _, text = (429, {}, "busy") if len(self.seen) == 1 else openai_reply("é ok")
        self.send_response(status)
        self.send_header("Retry-After", "3")
        self.end_headers()
        self.wfile.write(text.encode())

    def log_message(self, *args):
        pass


def test_real_http_request_with_retry(tmp_path):
    server = HTTPServer(("127.0.0.1", 0), LocalServer)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    waits = []
    try:
        url = f"http://127.0.0.1:{server.server_port}/v1"
        c = client(tmp_path, llm.send_http, waits, provider="openai", base_url=url)
        assert ask(c) == "é ok"
    finally:
        server.shutdown()
        server.server_close()
    assert int(waits[0]) == 3
    assert LocalServer.seen == [("/v1/chat/completions", f"Bearer {KEY}", "test-model")] * 2


def test_without_a_cache_folder_nothing_is_saved_or_reused():
    asked = LLMClient(settings(), None, send=FakeServer(gemini_reply(), gemini_reply()))
    for _ in range(2):
        ask(asked)
    assert (asked.calls, asked.cache_hits) == (2, 0)
