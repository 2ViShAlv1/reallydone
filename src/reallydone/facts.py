"""Fact reader: list what really changed, using only the tool log and the starting records.

No AI here. If a change cannot be read for certain, the result holds an "unreadable" marker,
so the gate can send the chat to a human instead of guessing.
"""

import json
from functools import cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import Field

from reallydone.models import Conversation, Domain, Fact, StrictModel, ToolEvent

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "config"
RECORDS_DIR = ROOT / "data" / "raw" / "tau_bench" / "envs"
RECORD_FILES: dict[Domain, list[str]] = {
    "airline": ["reservations", "users"],
    "retail": ["orders", "users"],
}

Record = dict[str, Any]
InitialRecords = dict[str, dict[str, Record]]  # {"orders": {"#W1": {...}}, "users": {...}}


class ActionRule(StrictModel):
    """One entry of config/actions.yaml."""

    name: str
    tool: str
    record: str
    id_field: str
    fields: list[str]
    about: str  # for the LLM prompt, as are the params
    params: list[str]
    side_effects: list[str] = Field(default_factory=list)
    creates: bool = False
    evidence: str = "record"


@cache
def load_rules() -> tuple[dict[str, list[ActionRule]], frozenset[str]]:
    """Return the actions grouped by tool, and the tools that only read."""
    config = yaml.safe_load((CONFIG_DIR / "actions.yaml").read_text("utf-8"))
    by_tool: dict[str, list[ActionRule]] = {}
    for name, entry in config["actions"].items():
        by_tool.setdefault(entry["tool"], []).append(ActionRule(name=name, **entry))
    return by_tool, frozenset(config["read_only_tools"])


@cache
def load_quirks() -> dict[str, Any]:
    return yaml.safe_load((CONFIG_DIR / "known_quirks.yaml").read_text("utf-8"))


def load_initial_records(domain: Domain, folder: Path = RECORDS_DIR) -> InitialRecords:
    """Load the company records as they were before any chat started."""
    return {
        kind: json.loads((folder / domain / "data" / f"{kind}.json").read_text("utf-8"))
        for kind in RECORD_FILES[domain]
    }


def same_value(field: str, before: Any, after: Any) -> bool:
    """Compare two values, looking only at the parts that matter (see known_quirks.yaml)."""
    parts = load_quirks()["compare_only"].get(field)
    if parts and isinstance(before, list) and isinstance(after, list):
        return sorted([str(item.get(p)) for p in parts] for item in before) == sorted(
            [str(item.get(p)) for p in parts] for item in after
        )
    return before == after


def is_full_record(result: Any, rules: list[ActionRule], entity_id: str) -> bool:
    """A usable answer is a record of the right order, booking or user, with nothing missing."""
    if not entity_id or not isinstance(result, dict):
        return False
    if result.get(rules[0].id_field, entity_id) != entity_id:
        return False
    return all(field in result for rule in rules for field in rule.fields)


def read_facts(conversation: Conversation, initial_records: InitialRecords) -> list[Fact]:
    """Replay the tool log in order and return every field that really changed."""
    by_tool, read_only = load_rules()
    known: dict[tuple[str, str], Record | None] = {}  # None = we lost track of this record
    stale: dict[str, Any] = {}  # true value of a field the system forgets to update
    facts: list[Fact] = []

    for event in conversation.tool_events:
        if not event.ok or event.name in read_only:
            continue
        rules = by_tool.get(event.name)
        if rules is None:
            facts.append(unreadable(event.name, "", event))
            continue

        rule, result = rules[0], event.result
        entity_id = str(event.arguments.get(rule.id_field) or "")
        if not entity_id and rule.creates and isinstance(result, dict):
            entity_id = str(result.get(rule.id_field) or "")  # a new booking gets its id here
        key = (rule.record, entity_id)
        if rule.creates:
            before: Record | None = {}
        elif key in known:
            before = known[key]
        else:
            before = initial_records.get(rule.record, {}).get(entity_id)

        full = is_full_record(result, rules, entity_id)
        # A field that vanished means the answer was cut off, not that the field was deleted.
        if not full or before is None or not set(before) <= set(result):
            facts.append(unreadable(rule.name, entity_id, event))
            # With no "before" we cannot tell what changed, but we can compare from here on.
            known[key] = result if full and before is None else None
            stale.pop(entity_id, None)
            continue

        facts += compare(rules, entity_id, before, result, event, stale)
        known[key] = result
    return facts


def compare(
    rules: list[ActionRule],
    entity_id: str,
    before: Record,
    after: Record,
    event: ToolEvent,
    stale: dict[str, Any],
) -> list[Fact]:
    """Turn the difference between two versions of a record into facts."""
    changed = {
        field: (before.get(field), value, rules[0].evidence)
        for field, value in after.items()
        if field != rules[0].id_field
        and not (field in before and same_value(field, before[field], value))
    }
    if quirk := load_quirks()["stale_fields"].get(event.name):
        field, proof = quirk["field"], quirk["proof"]
        current = stale.get(entity_id, before.get(field))
        wanted = event.arguments.get(field)
        if field in changed:  # a system without the bug: the record itself is the proof
            stale[entity_id] = after[field]
        elif wanted is not None and wanted != current and proof in changed:
            changed[field] = (current, wanted, "call_and_payment")
            stale[entity_id] = wanted

    # When one tool covers two actions, shared fields go to an action that really happened.
    happened = [r for r in rules if any(f in changed for f in main_fields(r, rules))] or rules
    return [
        Fact(
            action=action_for(field, happened).name,
            entity_id=entity_id,
            field=field,
            before=old,
            after=new,
            event_index=event.index,
            evidence=evidence,
        )
        for field, (old, new, evidence) in changed.items()
    ]


def main_fields(rule: ActionRule, rules: list[ActionRule]) -> list[str]:
    """Fields that point to this action only, not to another action of the same tool."""
    shared = {f for other in rules if other is not rule for f in other.fields + other.side_effects}
    return [field for field in rule.fields if field not in shared]


def action_for(field: str, rules: list[ActionRule]) -> ActionRule:
    return next((rule for rule in rules if field in rule.fields), rules[0])


def unreadable(action: str, entity_id: str, event: ToolEvent) -> Fact:
    return Fact(
        action=action,
        entity_id=entity_id,
        field="record",
        before=None,
        after=None,
        event_index=event.index,
        evidence="unreadable",
    )
