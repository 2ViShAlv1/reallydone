"""LLM client: sends one prompt, returns the text of the answer. It knows nothing about chats.

Works with Gemini and with any OpenAI-compatible server. Every answer is kept on disk, so
asking the same question again makes no call. Any problem raises LLMError.

Request formats checked on 2026-12-22 against Google's API definition (v1beta), where
`responseFormat` replaces the deprecated `responseSchema`, and Groq's structured output page.
Newer Gemini models ignore `temperature`, so the disk cache is what makes a run repeatable.
"""

import hashlib
import json
import os
import random
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from http.client import HTTPException
from pathlib import Path
from typing import Any

CACHE_DIR = Path(__file__).resolve().parents[2] / "data" / "cache" / "llm"
DEFAULT_URLS = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta",
    "openai": "https://api.openai.com/v1",
}
TIMEOUT_SECONDS = 60
THINKING_LEVELS = ("", "minimal", "low", "medium", "high")  # "" is the model's own default
RETRY_WAITS = (2, 4, 8, 16, 32)  # together just over one minute, the usual rate limit window
LONGEST_WAIT = 60

Reply = tuple[int, Mapping[str, str], str]  # status, headers, body
Sender = Callable[[str, dict[str, str], dict[str, Any]], Reply]


class LLMError(Exception):
    """No usable answer. The caller must treat the chat as not checked."""


@dataclass(frozen=True)
class Settings:
    provider: str
    model: str
    api_key: str = field(repr=False)  # keep the key out of logs and error messages
    base_url: str
    max_calls: int = 100
    json_mode: str = "schema"
    thinking: str = ""


def load_settings(env: Mapping[str, str] = os.environ) -> Settings:
    """Read the LLM_* variables. An empty variable counts as not set."""
    provider = env.get("LLM_PROVIDER") or "gemini"
    json_mode = env.get("LLM_JSON_MODE") or "schema"
    max_calls = env.get("LLM_MAX_CALLS_PER_RUN") or "100"
    thinking = env.get("LLM_THINKING") or ""
    if provider not in DEFAULT_URLS:
        raise LLMError(f"LLM_PROVIDER must be one of {sorted(DEFAULT_URLS)}")
    if json_mode not in ("schema", "object"):
        raise LLMError("LLM_JSON_MODE must be 'schema' or 'object'")
    if thinking not in THINKING_LEVELS:
        raise LLMError("LLM_THINKING must be empty, minimal, low, medium or high")
    if thinking and provider != "gemini":
        raise LLMError("LLM_THINKING works only with LLM_PROVIDER=gemini")
    if not max_calls.isdecimal():
        raise LLMError("LLM_MAX_CALLS_PER_RUN must be a whole number")
    if not env.get("LLM_MODEL"):
        raise LLMError("LLM_MODEL is not set. See env.example")
    return Settings(
        provider=provider,
        model=env["LLM_MODEL"],
        api_key=env.get("LLM_API_KEY") or "",
        base_url=(env.get("LLM_BASE_URL") or DEFAULT_URLS[provider]).rstrip("/"),
        max_calls=int(max_calls),
        json_mode=json_mode,
        thinking=thinking,
    )


def send_http(url: str, headers: dict[str, str], body: dict[str, Any]) -> Reply:
    """POST JSON. An HTTP error status is a normal reply here; a broken connection raises."""
    request = urllib.request.Request(
        url, json.dumps(body).encode(), {"Content-Type": "application/json", **headers}
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as reply:
            return reply.status, reply.headers, reply.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        return error.code, error.headers, error.read().decode("utf-8", "replace")


class LLMClient:
    def __init__(
        self,
        settings: Settings,
        cache_dir: Path | None = CACHE_DIR,  # None saves nothing, for chats of real customers
        send: Sender = send_http,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.settings = settings
        self.cache_dir = cache_dir
        self.send = send
        self.sleep = sleep
        self.calls = 0  # real requests made, including repeated ones
        self.cache_hits = 0

    def ask(self, system: str, prompt: str, schema: dict[str, Any], prompt_version: str) -> str:
        """Return the answer text, from disk when the same question was asked before."""
        file = self.cache_file(system, prompt, schema, prompt_version)
        cached = read_cache(file) if file else None
        if cached is not None:
            self.cache_hits += 1
            return cached
        build, read = PROVIDERS[self.settings.provider]
        answer = read(self.call(*build(self.settings, system, prompt, schema)))
        if file:
            model = self.settings.model
            write_cache(file, {"model": model, "prompt_version": prompt_version, "answer": answer})
        return answer

    def cache_file(
        self, system: str, prompt: str, schema: dict[str, Any], prompt_version: str
    ) -> Path | None:
        if self.cache_dir is None:
            return None
        s = self.settings
        # The whole question is part of the name, so an edited prompt never finds an old answer.
        parts = [s.provider, s.base_url, s.model, s.json_mode, s.thinking]
        key = json.dumps([*parts, prompt_version, system, prompt, schema], sort_keys=True)
        return self.cache_dir / f"{hashlib.sha256(key.encode()).hexdigest()}.json"

    def call(self, url: str, headers: dict[str, str], body: dict[str, Any]) -> Any:
        """Send the request. Wait and repeat when the server is busy or not reachable."""
        headers = {"User-Agent": "llm-client/1.0", **headers}
        for wait in (*RETRY_WAITS, None):  # None marks the last try
            if self.calls >= self.settings.max_calls:
                raise LLMError(f"Call limit of {self.settings.max_calls} per run reached")
            self.calls += 1
            asked_wait = 0.0
            try:
                status, reply_headers, text = self.send(url, headers, body)
            except (OSError, HTTPException) as error:  # timeouts are OSErrors too
                problem = f"Connection problem: {type(error).__name__}"
            except ValueError as error:  # a wrong LLM_BASE_URL, or a reply that is not text
                raise LLMError(f"Request not possible: {type(error).__name__}") from error
            else:
                if status == 200:
                    return parse_json(text)
                problem = f"HTTP {status}: {text[:300]}"
                if status not in (408, 429) and status < 500:
                    raise LLMError(problem)  # a wrong key or request will not fix itself
                asked_wait = seconds(reply_headers.get("Retry-After"))
            if wait is None or asked_wait > LONGEST_WAIT:
                raise LLMError(problem)
            self.sleep(max(wait, asked_wait) + random.random())
        raise AssertionError("unreachable")


def read_cache(file: Path) -> str | None:
    """A missing or damaged file simply means we have to ask again."""
    try:
        answer = json.loads(file.read_text("utf-8"))["answer"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return answer if isinstance(answer, str) else None


def write_cache(file: Path, content: dict[str, str]) -> None:
    """Fail loudly: without saved answers, every new run would use up the call limit again."""
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        # Write next to the target first, so a stopped run never leaves half a file.
        unfinished = file.with_suffix(".tmp")
        unfinished.write_text(json.dumps(content, indent=2), "utf-8")
        unfinished.replace(file)
    except OSError as error:
        raise LLMError(f"Cannot save the answer in {file.parent}") from error


def seconds(retry_after: str | None) -> float:
    return float(retry_after) if retry_after and retry_after.strip().isdecimal() else 0.0


def parse_json(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError as error:
        raise LLMError("The server did not answer with JSON") from error


def gemini_request(
    settings: Settings, system: str, prompt: str, schema: dict[str, Any]
) -> tuple[str, dict[str, str], dict[str, Any]]:
    if not settings.api_key:
        raise LLMError("LLM_API_KEY is not set. See env.example")
    config: dict[str, Any] = {
        "temperature": 0,
        "responseFormat": {"text": {"mimeType": "APPLICATION_JSON", "schema": schema}},
    }
    if settings.thinking:
        config["thinkingConfig"] = {"thinkingLevel": settings.thinking.upper()}
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": config,
    }
    url = f"{settings.base_url}/models/{settings.model}:generateContent"
    # The key goes in a header and not in the URL, because URLs end up in logs.
    return url, {"x-goog-api-key": settings.api_key}, body


def gemini_answer(data: Any) -> str:
    try:
        if reason := data.get("promptFeedback", {}).get("blockReason"):
            raise LLMError(f"The prompt was blocked: {reason}")
        candidate = data["candidates"][0]
        if candidate["finishReason"] != "STOP":
            raise LLMError(f"The answer is not complete: {candidate['finishReason']}")
        parts = candidate["content"]["parts"]
        return "".join(p["text"] for p in parts if "text" in p and not p.get("thought"))
    except (KeyError, IndexError, TypeError, AttributeError) as error:
        raise LLMError("The answer has an unexpected shape") from error


def openai_request(
    settings: Settings, system: str, prompt: str, schema: dict[str, Any]
) -> tuple[str, dict[str, str], dict[str, Any]]:
    response_format: dict[str, Any] = {
        "type": "json_schema",
        "json_schema": {"name": "answer", "strict": True, "schema": schema},
    }
    if settings.json_mode == "object":  # the server cannot enforce the schema, so we show it
        response_format = {"type": "json_object"}
        system = f"{system}\n\nJSON schema of the answer:\n{json.dumps(schema)}"
    body = {
        "model": settings.model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0,
        "response_format": response_format,
    }
    # A server on your own computer needs no key.
    headers = {"Authorization": f"Bearer {settings.api_key}"} if settings.api_key else {}
    return f"{settings.base_url}/chat/completions", headers, body


def openai_answer(data: Any) -> str:
    try:
        choice = data["choices"][0]
        if choice["message"].get("refusal"):
            raise LLMError("The model refused to answer")
        if choice["finish_reason"] != "stop":
            raise LLMError(f"The answer is not complete: {choice['finish_reason']}")
        content = choice["message"]["content"]
    except (KeyError, IndexError, TypeError, AttributeError) as error:
        raise LLMError("The answer has an unexpected shape") from error
    if not isinstance(content, str):
        raise LLMError("The answer has an unexpected shape")
    return content


PROVIDERS = {
    "gemini": (gemini_request, gemini_answer),
    "openai": (openai_request, openai_answer),
}
