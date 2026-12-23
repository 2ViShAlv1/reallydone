"""The one entry point: check a draft message before it goes to the customer.

    checker = Checker.from_config("my_actions.yaml")
    decision = checker.review(chat, draft_message, tool_events, initial_records)
    if decision.action == "SEND": ...

`review` never raises an error. Whatever goes wrong, the answer is ESCALATE.
"""

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any, Self

from reallydone.config import Config, load_config
from reallydone.extract import Reader, extract
from reallydone.facts import InitialRecords, read_facts
from reallydone.gate import decide, escalate
from reallydone.llm import LLMClient, LLMError, load_settings
from reallydone.matcher import build_world, match
from reallydone.models import Chat, Decision, Extraction, Message, ToolEvent

LLM_CALLS_PER_REVIEW = 3  # with the waits in between, a caller gets an answer in reasonable time
MAX_CHARACTERS = 200_000  # chat and draft together. Nobody has tested the LLM on more


class Checker:
    def __init__(self, config: Config, client: Reader | None = None) -> None:
        """Without a client, the LLM_* environment variables say which language model to ask."""
        self.config = config
        self.client = client

    @classmethod
    def from_config(cls, path: str | Path, client: Reader | None = None) -> Self:
        """Raises ConfigError when the file has a mistake, so that it is found at the start."""
        return cls(load_config(path), client)

    def review(
        self,
        chat: Sequence[Message | dict[str, Any]],
        draft_message: str,
        tool_events: Sequence[ToolEvent | dict[str, Any]],
        initial_records: InitialRecords,
        chat_id: str = "chat",
    ) -> Decision:
        """Check one draft.

        `chat` and `tool_events` hold everything up to the draft, in order. Without an "index",
        they are numbered here. `initial_records` holds the records as they were before the chat.
        """
        try:
            whole = Chat(id=chat_id, messages=numbered(chat), tool_events=numbered(tool_events))
            client = self.client or client_without_memory()
        except LLMError:
            return escalate("The language model is not set up.")
        except Exception as error:
            return escalate(f"The chat has an unknown format ({type(error).__name__}).")
        return review(whole, draft_message, initial_records, client, self.config)


def numbered(entries: Sequence[Any]) -> list[Any]:
    """Give each entry its place, but only when none of them has one."""
    if any(not isinstance(entry, dict) or "index" in entry for entry in entries):
        return list(entries)
    return [{"index": index, **entry} for index, entry in enumerate(entries, start=1)]


def client_without_memory() -> LLMClient:
    """These may be chats of real customers, so nothing is saved to disk."""
    settings = load_settings()
    calls = min(settings.max_calls, LLM_CALLS_PER_REVIEW)
    return LLMClient(replace(settings, max_calls=calls), cache_dir=None)


def review(
    chat: Chat, draft_message: str, initial_records: InitialRecords, client: Reader, config: Config
) -> Decision:
    """Read the chat with the LLM, then let code decide."""
    try:
        if sum(len(m.text) for m in chat.messages) + len(draft_message) > MAX_CHARACTERS:
            return escalate("The chat is too long to check.")
        extraction = extract(chat.messages, draft_message, client, config)
        if extraction.status == "failed":
            # The details can hold a raw server error, which is nothing for a user to read.
            return escalate("The language model gave no usable answer.")
        return judge(chat, draft_message, initial_records, extraction, config)
    except Exception as error:  # whatever goes wrong, never send unchecked
        # Only the kind of error: its text could hold customer data.
        return escalate(f"The checker stopped with {type(error).__name__}.")


def judge(
    chat: Chat,
    draft_message: str,
    initial_records: InitialRecords,
    extraction: Extraction,
    config: Config,
    use_risk: bool | None = None,
) -> Decision:
    """The part without AI: compare what was read with what really changed, and decide."""
    facts = read_facts(chat, initial_records, config)
    readable = [fact for fact in facts if fact.evidence != "unreadable"]
    world = build_world(initial_records, chat.tool_events, config)
    items = match(extraction, readable, world)
    return decide(chat, draft_message, extraction, facts, items, config, use_risk)
