"""The one entry point: check a draft message before it goes to the customer."""

from reallydone.extract import extract
from reallydone.facts import InitialRecords, read_facts
from reallydone.gate import decide, escalate
from reallydone.llm import LLMClient, load_settings
from reallydone.matcher import build_world, match
from reallydone.models import Conversation, Decision, Extraction


def review(
    conversation: Conversation,
    draft_message: str,
    initial_records: InitialRecords,
    client: LLMClient | None = None,
) -> Decision:
    """Check one draft. `conversation` holds the chat and the tool log up to the draft.

    Without a client, the one from the LLM_* environment variables is used.
    """
    try:
        client = client or LLMClient(load_settings())
        extraction = extract(conversation.messages, draft_message, client)
        if extraction.status == "failed":
            # The details can hold a raw server error, which is nothing for a user to read.
            return escalate("The language model gave no usable answer.")
        return judge(conversation, draft_message, initial_records, extraction)
    except Exception as error:  # whatever goes wrong, never send unchecked
        # Only the kind of error: its text could hold customer data.
        return escalate(f"The checker stopped with {type(error).__name__}.")


def judge(
    conversation: Conversation,
    draft_message: str,
    initial_records: InitialRecords,
    extraction: Extraction,
    use_risk: bool | None = None,
) -> Decision:
    """The part without AI: compare what was read with what really changed, and decide."""
    facts = read_facts(conversation, initial_records)
    readable = [fact for fact in facts if fact.evidence != "unreadable"]
    items = match(extraction, readable, build_world(initial_records, conversation.tool_events))
    return decide(conversation, draft_message, extraction, facts, items, use_risk)
