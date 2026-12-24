"""Risk score: how much does this chat look like chats where the job went wrong?

A small logistic regression. It is only a hint for messages where the matcher is UNSURE, and
gate.py decides what to do with it. It uses numbers that code can count, and no LLM. The weights
are plain numbers in config/risk_model.json, written by eval/train_risk.py.
"""

import json
import math
import re
from functools import cache
from pathlib import Path

from reallydone.extract import was_said
from reallydone.facts import CONFIG_DIR, load_rules
from reallydone.models import Conversation, StrictModel
from reallydone.policy import load_policy

MODEL_FILE = CONFIG_DIR / "risk_model.json"
MONEY = re.compile(r"\$\s?\d")


class Weight(StrictModel):
    mean: float
    spread: float  # the standard deviation in the training chats
    weight: float


class RiskModel(StrictModel):
    version: str
    limit: float  # below this risk an unsure message may go out
    intercept: float
    features: dict[str, Weight]
    training_tasks: list[str]


def features(chat: Conversation, draft: str) -> dict[str, float]:
    """Only things that are known at the moment of the draft."""
    write_tools = load_rules()[0]
    writes = [e for e in chat.tool_events if e.name in write_tools]
    calls = [(e.name, json.dumps(e.arguments, sort_keys=True)) for e in chat.tool_events]
    said = {
        role: [m.text for m in chat.messages if m.role == role] for role in ("user", "assistant")
    }
    refusals = [
        text for text in said["assistant"] if any(was_said(w, text) for w in refusal_words())
    ]
    return {
        "customer_messages": len(said["user"]),
        "customer_words": sum(len(text.split()) for text in said["user"]),
        "customer_questions": sum("?" in text for text in said["user"]),
        "agent_refusals": len(refusals),
        "draft_words": len(draft.split()),
        "draft_amounts": len(MONEY.findall(draft)),
        "lookups": len(calls) - len(writes),
        "changes": sum(e.ok for e in writes),
        "kinds_of_change": len({e.name for e in writes if e.ok}),
        "failed_calls": sum(not e.ok for e in chat.tool_events),
        "failed_changes": sum(not e.ok for e in writes),
        "repeated_calls": len(calls) - len(set(calls)),
    }


def refusal_words() -> list[str]:
    return load_policy().refusal_words


@cache
def load_model(path: Path = MODEL_FILE) -> RiskModel:
    return RiskModel.model_validate_json(path.read_text("utf-8"))


def score(values: dict[str, float], model: RiskModel) -> float:
    """From 0 (looks fine) to 1 (looks wrong). A model with other features is an error."""
    if values.keys() != model.features.keys():
        raise ValueError("The risk model was trained on other features")
    total = model.intercept + sum(
        w.weight * (values[name] - w.mean) / w.spread for name, w in model.features.items()
    )
    return 1 / (1 + math.exp(-total))
