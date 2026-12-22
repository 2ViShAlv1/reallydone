"""Data types shared by the whole project. Labels never appear here."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

Domain = Literal["airline", "retail"]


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
