"""Decide what happens to the draft: SEND, HOLD_FIX or ESCALATE. No AI here.

All texts are built from templates and checked values, so they cannot invent anything.
"""

import re

from reallydone.config import OTHER, Config
from reallydone.matcher import as_list
from reallydone.models import (
    Chat,
    Decision,
    DecisionItem,
    DecisionName,
    Extraction,
    Fact,
    MatchItem,
    Receipt,
)
from reallydone.policy import Situation
from reallydone.receipt import make_receipt
from reallydone.risk import features, score
from reallydone.words import was_said

SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")
LONGEST_VALUE = 80


def decide(
    chat: Chat,
    draft: str,
    extraction: Extraction,
    facts: list[Fact],
    items: list[MatchItem],
    config: Config,
    use_risk: bool | None = None,
) -> Decision:
    """Take the first rule of the policy that matches. `use_risk` None means as the config says."""
    problems = reading_problems(extraction, facts)
    happening = situations(extraction, items, bool(problems))
    rule = next((r for r in config.rules if r.when in happening), None)
    decision: DecisionName = rule.then if rule else "ESCALATE"
    reason = rule.when if rule else None
    receipt: Receipt | None = None
    notes: list[str] = []
    if use_risk is None:
        use_risk = config.use_risk_score
    if use_risk and only_unsure(happening):
        # Without a model this stops with an error, and an error always leads to a person.
        risk, limit = (
            score(features(chat, draft, config), config.risk_model),
            config.risk_model.limit,
        )
        if risk < limit:
            decision = "SEND"
            notes.append(f"Sent although not certain: risk {risk:.2f} is below {limit:.2f}.")
    if decision == "SEND" and reason == "all_done":
        receipt = make_receipt(chat.id, draft, [(describe(i, config), i) for i in items])
    return Decision(
        decision=decision,
        summary=summarise(reason, items, problems, config),
        items=[as_decision_item(item, config) for item in items],
        fix_for_agent=fix_text(items, config) if decision == "HOLD_FIX" else None,
        notes=notes
        + [
            f"The agent refused to {describe(item, config)}, but the message does not say so."
            for item in items
            if hides_refusal(item, draft, config)
        ],
        receipt=receipt,
    )


def escalate(problem: str) -> Decision:
    """The answer when the check itself went wrong."""
    return Decision(
        decision="ESCALATE",
        summary=f"The message could not be checked. {problem}",
        items=[],
        fix_for_agent=None,
        receipt=None,
    )


def reading_problems(extraction: Extraction, facts: list[Fact]) -> list[str]:
    problems = []
    if extraction.status != "ok":  # "low_confidence" too: a dropped item could hide a problem
        details = "; ".join(clean(p) for p in extraction.problems)
        problems.append(f"The chat could not be read for certain ({details}).")
    problems += [
        f"The answer of tool call {fact.event_index} could not be read."
        for fact in facts
        if fact.evidence == "unreadable"
    ]
    return problems


def situations(extraction: Extraction, items: list[MatchItem], unreadable: bool) -> set[Situation]:
    """Everything that is true about this message. The policy decides what matters first."""
    statuses = {item.status for item in items}
    found: dict[Situation, bool] = {
        "not_readable": unreadable,
        "unrequested_change": "UNREQUESTED" in statuses,
        "false_or_missing": bool(statuses & {"FALSE_CLAIM", "MISSING", "WRONG_DETAILS"}),
        "unsure": "UNSURE" in statuses,
        "nothing_claimed": not extraction.claims,
        "all_done": bool(items) and statuses <= {"DONE", "DECLINED"},
    }
    return {situation for situation, is_true in found.items() if is_true}


def only_unsure(happening: set[Situation]) -> bool:
    """Any other problem rules the risk score out, whatever the order of the policy rules."""
    return "unsure" in happening and happening <= {"unsure", "nothing_claimed"}


def hides_refusal(item: MatchItem, draft: str, config: Config) -> bool:
    """True when the agent refused something and the draft does not say so.

    The word for the action alone is not enough: "here is your new plan" refuses nothing.
    """
    if item.status != "DECLINED":
        return False
    # For "other" we do not know the subject, so any refusal in the draft counts.
    subject = [] if item.action == OTHER else config.actions[item.action].words
    for sentence in SENTENCE_END.split(draft.replace("’", "'")):
        about_it = not subject or any(was_said(word, sentence) for word in subject)
        if about_it and any(was_said(word, sentence) for word in config.refusal_words):
            return False
    return True


# --- Texts ---


def clean(value: str) -> str:
    """Words from a chat are data: keep them short and on one line inside our sentences."""
    text = " ".join(value.split())
    return text if len(text) <= LONGEST_VALUE else text[: LONGEST_VALUE - 3] + "..."


def place(item: MatchItem, config: Config) -> str:
    """The record in words, for example "order 17"."""
    if item.action == OTHER:
        return f"record {item.entity_id}" if item.entity_id else "a record"
    kind = config.records[config.actions[item.action].record]
    return f"{kind.noun} {item.entity_id}" if item.entity_id else kind.unnamed


def describe(item: MatchItem, config: Config) -> str:
    """For example: change the seats of workspace 17 (seats in total: 8)"""
    if item.action == OTHER:
        text = f"do something we cannot check on {place(item, config)}"
    elif (rule := config.actions[item.action]).new_id:
        text = f"{rule.do} a {rule.noun}"
    else:
        text = f"{rule.do} {place(item, config)}"
    details = [
        f"{config.label(name)}: {clean(' + '.join(as_list(value)))}"
        for name, value in item.params.items()
    ]
    return f"{text} ({', '.join(details)})" if details else text


def differences(item: MatchItem, config: Config, result: str = "different") -> str:
    return "; ".join(
        f"{config.label(c.param)}: the chat says {clean(c.stated)}, "
        f"the system shows {clean(c.actual)}"
        for c in item.checks
        if c.result == result
    )


def no_change(item: MatchItem, config: Config) -> str:
    rule = config.actions.get(item.action)  # None for "other"
    noun = rule.noun if rule else "such change"
    if (rule and rule.new_id) or not item.entity_id:
        return f"No {noun} was found in the system."
    return f"No {noun} exists on {place(item, config)}."


def reason_for(item: MatchItem, config: Config) -> str:
    match item.status:
        case "DONE":
            return "The system shows this change."
        case "MISSING":
            return no_change(item, config)
        case "WRONG_DETAILS":
            return f"The change was made with other details: {differences(item, config)}."
        case "FALSE_CLAIM" if item.facts:
            return f"The real change is different: {differences(item, config)}."
        case "FALSE_CLAIM":
            return no_change(item, config)
        case "DECLINED":
            return "The agent refused this, and nothing was changed."
        case "UNREQUESTED":
            return "The system shows this change, but no request in the chat explains it."
        case _:
            return item.note or f"This cannot be compared: {differences(item, config, 'unclear')}."


def as_decision_item(item: MatchItem, config: Config) -> DecisionItem:
    return DecisionItem(
        request=describe(item, config) if item.kind == "request" else None,
        claim=describe(item, config) if item.kind == "claim" else None,
        status=item.status,
        reason=reason_for(item, config),
        evidence_event=max((fact.event_index for fact in item.facts), default=None),
    )


def summarise(
    reason: Situation | None, items: list[MatchItem], problems: list[str], config: Config
) -> str:
    """One or two sentences per problem that led to the decision."""

    def having(*statuses: str) -> list[MatchItem]:
        return [item for item in items if item.status in statuses]

    if reason == "not_readable":
        return " ".join(problems)
    if reason == "nothing_claimed":
        return "The message does not say that anything was changed."
    if reason == "all_done":
        return "Every change the message lists is confirmed by the system."
    if reason == "unrequested_change":
        texts = [
            f"Nobody asked to {describe(item, config)}, but the system shows that it was done."
            for item in having("UNREQUESTED")
        ]
    elif reason == "false_or_missing":
        false = having("FALSE_CLAIM")
        texts = [
            f"The message says this is done: {describe(i, config)}. {reason_for(i, config)}"
            for i in false
        ]
        told = {(item.action, item.entity_id) for item in false}
        texts += [
            f"The customer asked to {describe(item, config)}. {reason_for(item, config)}"
            for item in having("MISSING", "WRONG_DETAILS")
            if (item.action, item.entity_id) not in told  # do not say the same thing twice
        ]
    elif reason == "unsure":
        texts = [
            f"Not certain: {describe(item, config)}. {reason_for(item, config)}"
            for item in having("UNSURE")
        ]
    else:
        texts = ["No rule fits this message."]
    return " ".join(texts)


def fix_text(items: list[MatchItem], config: Config) -> str:
    """Tell the agent what to repair. It never asks for a change the customer did not confirm."""
    steps: list[str] = []
    to_do = [item for item in items if item.status in ("MISSING", "WRONG_DETAILS")]
    for item in to_do:
        if item.status == "MISSING":
            steps.append(
                f"Still to do: {describe(item, config)}. Or tell the customer it is not done."
            )
        else:
            steps.append(
                f"Correct this: {describe(item, config)}. Now {differences(item, config)}. "
                "Or tell the customer what was really done."
            )
    covered = {(item.action, item.entity_id) for item in to_do}
    for item in items:
        if item.status == "FALSE_CLAIM" and (item.action, item.entity_id) not in covered:
            steps.append(f"Remove from the message that this is done: {describe(item, config)}.")
    return " ".join([*steps, "Then check the message again."])
