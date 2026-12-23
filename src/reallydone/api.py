"""The web API: POST /v1/review checks one draft message, GET /health says that we are awake.

It saves no chats, answers with plain error texts only, and limits size and speed.
Start it with: uv run uvicorn reallydone.api:app
"""

import logging
import os
import time
from collections import deque
from collections.abc import Callable
from dataclasses import replace

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import Field, ValidationError
from starlette.concurrency import run_in_threadpool

from reallydone.checker import review
from reallydone.gate import escalate
from reallydone.llm import LLMClient, LLMError, load_settings
from reallydone.models import Conversation, Decision, Domain, Message, StrictModel, ToolEvent

log = logging.getLogger("reallydone.api")

MAX_BODY_BYTES = 300_000
MAX_DRAFT_LENGTH = 8_000
MAX_MESSAGES = 100
MAX_TOOL_EVENTS = 200
LLM_CALLS_PER_REVIEW = 3  # with the waits in between, a caller gets an answer in reasonable time
PER_CALLER, FOR_EVERYONE = 10, 60  # reviews per minute
WINDOW_SECONDS = 60
LOCAL_WEBSITE = "http://localhost:5173"


class ReviewRequest(StrictModel):
    """`initial_records` holds the touched records as they were before the chat started."""

    domain: Domain
    messages: list[Message] = Field(min_length=1, max_length=MAX_MESSAGES)
    draft_message: str = Field(min_length=1, max_length=MAX_DRAFT_LENGTH)
    tool_events: list[ToolEvent] = Field(max_length=MAX_TOOL_EVENTS)
    initial_records: dict[str, dict[str, dict]]


class RateLimit:
    """Counts reviews in memory, which is enough for one small server."""

    def __init__(self, per_caller: int, everyone: int, clock: Callable[[], float]) -> None:
        self.per_caller, self.everyone, self.clock = per_caller, everyone, clock
        self.recent: deque[tuple[float, str]] = deque()

    def allows(self, caller: str) -> bool:
        now = self.clock()
        while self.recent and self.recent[0][0] <= now - WINDOW_SECONDS:
            self.recent.popleft()
        mine = sum(name == caller for _, name in self.recent)
        if mine >= self.per_caller or len(self.recent) >= self.everyone:
            return False
        self.recent.append((now, caller))
        return True


def client_without_memory() -> LLMClient:
    """These may be chats of real customers, so nothing is saved to disk."""
    settings = load_settings()
    calls = min(settings.max_calls, LLM_CALLS_PER_REVIEW)
    return LLMClient(replace(settings, max_calls=calls), cache_dir=None)


def error(status: int, text: str, **headers: str) -> JSONResponse:
    return JSONResponse({"error": text}, status, headers)


async def read_body(request: Request) -> bytes | None:
    """Stop reading as soon as it is too much. The stated length alone could be a lie."""
    body = b""
    async for part in request.stream():
        body += part
        if len(body) > MAX_BODY_BYTES:
            return None
    return body


def check(
    conversation: Conversation, asked: ReviewRequest, make_client: Callable[[], LLMClient]
) -> Decision:
    try:
        client = make_client()
    except LLMError:
        return escalate("The language model is not set up.")
    return review(conversation, asked.draft_message, asked.initial_records, client)


def create_app(
    make_client: Callable[[], LLMClient] = client_without_memory,
    per_caller: int = PER_CALLER,
    everyone: int = FOR_EVERYONE,
    clock: Callable[[], float] = time.monotonic,
) -> FastAPI:
    app = FastAPI(title="ReallyDone", docs_url=None, redoc_url=None, openapi_url=None)
    limit = RateLimit(per_caller, everyone, clock)
    websites = os.environ.get("REALLYDONE_WEB_ORIGINS") or LOCAL_WEBSITE

    @app.middleware("http")
    async def hide_crashes(request: Request, call_next: Callable) -> Response:
        try:
            return await call_next(request)
        except Exception as problem:  # the caller never sees our internals
            log.error("Request failed with %s", type(problem).__name__)
            return error(500, "Something went wrong on our side. The message was not checked.")

    # Added last, so it is the outer layer and also covers the error answers above.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[website.strip() for website in websites.split(",") if website.strip()],
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/v1/review")
    async def review_message(request: Request) -> Response:
        if not limit.allows(request.client.host if request.client else "unknown"):
            wait = {"Retry-After": str(WINDOW_SECONDS)}
            return error(429, "Too many requests. Please wait a minute.", **wait)
        body = await read_body(request)
        if body is None:
            return error(413, f"The request is larger than {MAX_BODY_BYTES} bytes.")
        try:
            asked = ReviewRequest.model_validate_json(body)
        except ValidationError as problem:
            # Name the places only: the wrong values may be customer data.
            places = {".".join(map(str, e["loc"])) or "body" for e in problem.errors()[:20]}
            return error(422, f"These parts do not fit the format: {', '.join(sorted(places))}")
        conversation = Conversation(
            id="api",
            agent="unknown",
            domain=asked.domain,
            task_id=0,
            trial=0,
            messages=asked.messages,
            tool_events=asked.tool_events,
        )
        # The check waits for the LLM, so it must not block the other requests.
        decision = await run_in_threadpool(check, conversation, asked, make_client)
        return JSONResponse(decision.model_dump(mode="json"))

    return app


app = create_app()
