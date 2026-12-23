"""The web API: POST /v1/review checks one draft message, GET /health says that we are awake.

It saves no chats, answers with plain error texts only, and limits size and speed.
REALLYDONE_CONFIG names the config of the company. Without it, config/actions.yaml is used.
Start it with: uv run uvicorn reallydone.api:app
"""

import logging
import os
import time
from collections import deque
from collections.abc import Callable

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import Field, ValidationError
from starlette.concurrency import run_in_threadpool

from reallydone.checker import Checker
from reallydone.models import Decision, Message, StrictModel, ToolEvent

log = logging.getLogger("reallydone.api")

MAX_BODY_BYTES = 300_000
MAX_DRAFT_LENGTH = 8_000
MAX_MESSAGES = 100
MAX_TOOL_EVENTS = 200
PER_CALLER, FOR_EVERYONE = 10, 60  # reviews per minute
WINDOW_SECONDS = 60
LOCAL_WEBSITE = "http://localhost:5173"
USUAL_CONFIG = "config/actions.yaml"  # in the folder where the server is started


class ReviewRequest(StrictModel):
    """`initial_records` holds the touched records as they were before the chat started."""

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


def check(checker: Checker, asked: ReviewRequest) -> Decision:
    return checker.review(
        asked.messages, asked.draft_message, asked.tool_events, asked.initial_records, "api"
    )


def create_app(
    checker: Checker | None = None,
    per_caller: int = PER_CALLER,
    everyone: int = FOR_EVERYONE,
    clock: Callable[[], float] = time.monotonic,
) -> FastAPI:
    if checker is None:  # a broken config stops the server here, before the first review
        checker = Checker.from_config(os.environ.get("REALLYDONE_CONFIG") or USUAL_CONFIG)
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
        # The check waits for the LLM, so it must not block the other requests.
        decision = await run_in_threadpool(check, checker, asked)
        return JSONResponse(decision.model_dump(mode="json"))

    return app


app = create_app()
