"""Fact reader: list what really changed, using only the tool log and the starting records.

No AI here. If a change cannot be read for certain, the result holds an "unreadable" marker,
so the gate can send the chat to a human instead of guessing.
"""

from typing import Any

from reallydone.config import ActionRule, Config
from reallydone.models import Chat, Fact, ToolEvent

Record = dict[str, Any]
InitialRecords = dict[str, dict[str, Record]]  # {"kind of record": {"its id": {...}}}


def same_value(field: str, before: Any, after: Any, config: Config) -> bool:
    """Compare two values, looking only at the parts that matter (`compare_only` in the config)."""
    parts = config.compare_only.get(field)
    if parts and isinstance(before, list) and isinstance(after, list):
        return sorted([str(item.get(p)) for p in parts] for item in before) == sorted(
            [str(item.get(p)) for p in parts] for item in after
        )
    return before == after


def is_full_record(result: Any, rules: list[ActionRule], entity_id: str) -> bool:
    """A usable answer is the right record with nothing missing."""
    if not entity_id or not isinstance(result, dict):
        return False
    if result.get(rules[0].id_field, entity_id) != entity_id:
        return False
    return all(field in result for rule in rules for field in rule.fields)


def read_facts(chat: Chat, initial_records: InitialRecords, config: Config) -> list[Fact]:
    """Replay the tool log in order and return every field that really changed."""
    known: dict[tuple[str, str], Record | None] = {}  # None = we lost track of this record
    stale: dict[str, Any] = {}  # true value of a field the system forgets to update
    facts: list[Fact] = []

    for event in chat.tool_events:
        if not event.ok or event.name in config.read_only_tools:
            continue
        rules = config.by_tool.get(event.name)
        if rules is None:
            facts.append(unreadable(event.name, "", event))
            continue

        rule, result = rules[0], event.result
        entity_id = str(event.arguments.get(rule.id_field) or "")
        if not entity_id and rule.creates and isinstance(result, dict):
            entity_id = str(result.get(rule.id_field) or "")  # a new record gets its id here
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

        facts += compare(rules, entity_id, before, result, event, stale, config)
        known[key] = result
    return facts


def compare(
    rules: list[ActionRule],
    entity_id: str,
    before: Record,
    after: Record,
    event: ToolEvent,
    stale: dict[str, Any],
    config: Config,
) -> list[Fact]:
    """Turn the difference between two versions of a record into facts."""
    changed = {
        field: (before.get(field), value, rules[0].evidence)
        for field, value in after.items()
        if field != rules[0].id_field
        and not (field in before and same_value(field, before[field], value, config))
    }
    if quirk := config.stale_fields.get(event.name):
        field, proof = quirk.field, quirk.proof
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
