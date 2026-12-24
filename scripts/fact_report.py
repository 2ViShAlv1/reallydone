"""Run the fact reader on every chat and check it against later lookups in the same log.

The check: starting record + our facts must equal what the system shows when the agent looks
the record up again. Lookups are not used by the fact reader, so this is independent proof.

Usage: uv run python scripts/fact_report.py   (writes results/fact_reader.json)
"""

import json
import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # lets this file run directly as well as from tests

from eval.company import CONFIG, Conversation, load_initial_records  # noqa: E402
from reallydone.facts import InitialRecords, read_facts, same_value  # noqa: E402
from reallydone.models import Fact  # noqa: E402

CONVERSATIONS_FILE = ROOT / "data" / "processed" / "conversations.jsonl"
RESULT_FILE = ROOT / "results" / "fact_reader.json"
LOOKUPS = {
    "get_order_details": ("orders", "order_id"),
    "get_reservation_details": ("reservations", "reservation_id"),
}


def later_lookups(
    chat: Conversation, facts: list[Fact], records: InitialRecords
) -> Iterator[tuple[int, list[str]]]:
    """For each lookup of a changed record, give its index and the fields that disagree."""
    for event in chat.tool_events:
        if not event.ok or event.name not in LOOKUPS:
            continue
        kind, id_field = LOOKUPS[event.name]
        entity_id = event.arguments[id_field]
        earlier = [f for f in facts if f.entity_id == entity_id and f.event_index < event.index]
        if not earlier:
            continue
        expected = {id_field: entity_id, **records[kind].get(entity_id, {})}
        # The system never stores the new cabin (known quirk), so a lookup cannot show it.
        expected |= {f.field: f.after for f in earlier if f.evidence == "record"}
        shown: dict[str, Any] = event.result
        fields = sorted(expected.keys() | shown.keys())
        yield (
            event.index,
            [f for f in fields if not same_value(f, expected.get(f), shown.get(f), CONFIG)],
        )


def main() -> int:
    records = {domain: load_initial_records(domain) for domain in ("airline", "retail")}
    totals: Counter[str] = Counter()
    by_action: Counter[str] = Counter()
    by_evidence: Counter[str] = Counter()
    problems: list[str] = []
    with CONVERSATIONS_FILE.open(encoding="utf-8") as file:
        for line in file:
            chat = Conversation.model_validate_json(line)
            facts = read_facts(chat, records[chat.domain], CONFIG)
            totals["chats"] += 1
            totals["chats_with_a_change"] += any(f.evidence != "unreadable" for f in facts)
            totals["chats_with_unreadable_record"] += any(f.evidence == "unreadable" for f in facts)
            totals["facts"] += len(facts)
            by_evidence.update(f.evidence for f in facts)
            by_action.update(action for action, _ in {(f.action, f.event_index) for f in facts})
            for index, wrong in later_lookups(chat, facts, records[chat.domain]):
                totals["later_lookups_checked"] += 1
                totals["later_lookups_that_disagree"] += bool(wrong)
                if wrong:
                    problems.append(f"{chat.id} event {index}: {wrong}")
    result = {
        "source": "tau-bench historical_trajectories (simulated customers)",
        "chats": totals["chats"],
        "chats_with_a_change": totals["chats_with_a_change"],
        "chats_with_unreadable_record": totals["chats_with_unreadable_record"],
        "facts": totals["facts"],
        "facts_by_evidence": dict(sorted(by_evidence.items())),
        "changes_by_action": dict(sorted(by_action.items())),
        "later_lookups_checked": totals["later_lookups_checked"],
        "later_lookups_that_disagree": totals["later_lookups_that_disagree"],
    }
    RESULT_FILE.write_text(json.dumps(result, indent=2) + "\n", "utf-8", newline="\n")
    print(json.dumps(result, indent=2))
    print("\n".join(problems[:20]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
