"""Data types shared by the whole project. Labels never appear here."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

Domain = Literal["airline", "retail"]

# The same names as in config/actions.yaml (a test compares them), plus "other".
ActionName = Literal[
    "cancel_order",
    "return_items",
    "exchange_items",
    "modify_order_items",
    "modify_order_address",
    "modify_order_payment",
    "modify_user_address",
    "book_flight",
    "cancel_flight",
    "change_flights",
    "change_cabin",
    "update_baggage",
    "change_passengers",
    "send_certificate",
    "other",
]
RequestState = Literal["confirmed", "asked", "withdrawn", "declined"]


class StrictModel(BaseModel):
    """Reject unknown fields, so a label can never slip in unnoticed."""

    model_config = ConfigDict(extra="forbid")


class Message(StrictModel):
    """Something the customer or the agent actually said."""

    index: int  # position in the original log, shared with ToolEvent.index
    role: Literal["user", "assistant"]
    text: str


class ToolEvent(StrictModel):
    """One tool call by the agent, together with what the system answered."""

    index: int  # position of the call in the original log
    name: str
    arguments: dict[str, Any]
    ok: bool  # False when the system answered with an error
    result: Any  # parsed record when possible, otherwise the plain text


class Conversation(StrictModel):
    id: str
    agent: str  # which AI model played the agent
    domain: Domain
    task_id: int
    trial: int
    messages: list[Message]
    tool_events: list[ToolEvent]


class Fact(StrictModel):
    """One field that really changed, and the tool call that proves it."""

    action: str  # a name from config/actions.yaml, e.g. "update_baggage"
    entity_id: str  # the order, booking or user, e.g. "FQ8APE"
    field: str  # e.g. "total_baggages"
    before: Any  # None when the field did not exist yet
    after: Any
    event_index: int  # ToolEvent.index of the call
    # "unreadable" is a marker, not a change: something may have changed that we cannot see.
    evidence: Literal["record", "call_and_payment", "text", "unreadable"]


class RequestItem(StrictModel):
    """One change the customer wanted, as far as it was said in the chat."""

    id: str  # "r1", "r2", ... given by our code
    action: ActionName
    entity_id: str | None  # None when nobody said an order, booking or user id
    params: dict[str, str | list[str]]  # words from the chat, not yet compared with any record
    state: RequestState
    quote: str  # exact words from the message at message_index
    message_index: int


class ClaimItem(StrictModel):
    """One change the draft message says is already completed."""

    action: ActionName
    entity_id: str | None
    params: dict[str, str | list[str]]
    quote: str  # exact words from the draft


class Extraction(StrictModel):
    """What the LLM read. Only status "ok" may ever lead to SEND."""

    status: Literal["ok", "low_confidence", "failed"]
    requests: list[RequestItem]
    claims: list[ClaimItem]
    problems: list[str]  # why the status is not "ok"


Status = Literal[
    "DONE",  # a real change fits the request (or supports the claim)
    "WRONG_DETAILS",  # the right change on the right record, but a stated value is different
    "MISSING",  # confirmed, but no such change exists
    "DECLINED",  # the agent said no, and nothing changed
    "UNSURE",  # not enough information to compare
    "UNREQUESTED",  # a real change that no request explains
    "FALSE_CLAIM",  # the draft says it is done, but no change supports it
]
DecisionName = Literal["SEND", "HOLD_FIX", "ESCALATE"]


class ValueCheck(StrictModel):
    """One value from the chat, compared with the value in the system."""

    param: str
    stated: str
    actual: str
    result: Literal["same", "different", "unclear"]


class MatchItem(StrictModel):
    """The status of one request, one claim or one unexplained change."""

    kind: Literal["request", "claim", "change"]
    action: str
    entity_id: str | None
    params: dict[str, str | list[str]]
    status: Status
    checks: list[ValueCheck]
    facts: list[Fact]  # the change it was compared with, empty when there is none
    note: str | None = None  # why it is UNSURE, when the checks do not say it


class DecisionItem(StrictModel):
    """A MatchItem in words. For an unrequested change, request and claim are both None."""

    request: str | None
    claim: str | None
    status: Status
    reason: str
    evidence_event: int | None  # ToolEvent.index of the last call behind the change


class ReceiptLine(StrictModel):
    text: str  # what was asked
    changes: list[Fact]  # the proof
    not_compared: list[str]  # stated values we could not compare, so nobody is misled


class Receipt(StrictModel):
    conversation_id: str
    message_sha256: str  # ties the receipt to exactly this message
    lines: list[ReceiptLine]


class Decision(StrictModel):
    decision: DecisionName
    summary: str
    items: list[DecisionItem]
    fix_for_agent: str | None
    notes: list[str] = []  # good to know, but no reason to stop the message
    receipt: Receipt | None
