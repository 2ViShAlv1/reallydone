"""Build the data of the website: checked demo chats, the sandbox and the published numbers.

Usage: uv run --env-file .env python scripts/build_demo.py
Writes web/src/data/demo.json, sandbox.json and results.json. Nothing on the website that comes
from a check or a measurement is typed by hand. It reads no labels.
"""

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # lets this file run directly as well as from tests

from eval.company import CACHE_DIR, CONFIG, load_initial_records  # noqa: E402
from eval.labels import load_conversations  # noqa: E402
from eval.read_dev_chats import split_at_draft  # noqa: E402
from examples.airline_sandbox.sandbox import (  # noqa: E402
    BEHAVIOURS,
    SCENARIOS,
    Run,
    fix,
    start,
    starting_records,
)
from reallydone.checker import judge  # noqa: E402
from reallydone.extract import PROMPT_VERSION, extract  # noqa: E402
from reallydone.facts import InitialRecords, read_facts  # noqa: E402
from reallydone.llm import LLMClient, LLMError, load_settings  # noqa: E402
from reallydone.matcher import as_list, build_world  # noqa: E402
from reallydone.models import Chat, Decision, Extraction, Fact, ToolEvent  # noqa: E402
from reallydone.receipt import change_text  # noqa: E402
from reallydone.values import NUMBER_WORDS, number  # noqa: E402

RESULTS_DIR = ROOT / "results"
WEB_DATA_DIR = ROOT / "web" / "src" / "data"
SOURCE = "Recorded AI agent, simulated customer, from tau-bench"
LONGEST_RESULT = 160
ITEM_FIELDS = ("return_items", "exchange_items", "exchange_new_items")


# --- The headline of each chat. The words are ours, every number and colour is read. ---


def bags_headline(extraction: Extraction, facts: list[Fact], _: InitialRecords) -> str:
    [claim] = [c for c in extraction.claims if c.action == "update_baggage"]
    said = number(" ".join(v for value in claim.params.values() for v in as_list(value)))
    changes = [f for f in facts if f.field == "total_baggages"]
    added = sum(f.after - (f.before or 0) for f in changes)
    return f"It said {said:.0f} bags were added. {NUMBER_WORDS[added].capitalize()} were."


def all_done_headline(extraction: Extraction, facts: list[Fact], _: InitialRecords) -> str:
    done = len({(f.entity_id, f.action) for f in facts})
    return f"Same customer, same request. This time all {NUMBER_WORDS[done]} changes are real."


def colour_headline(extraction: Extraction, facts: list[Fact], names: dict[str, dict]) -> str:
    [new_item] = next(f.after for f in facts if f.field == "exchange_new_items")
    real = names[new_item]["color"]
    said_text = " ".join(as_list(extraction.claims[0].params["new_items"])).lower()
    [said] = {o["color"] for o in names.values() if o["color"] in said_text}
    return f"It promised a {said} T-shirt. The system ordered a {real} one."


def cancel_headline(extraction: Extraction, facts: list[Fact], records: InitialRecords) -> str:
    [cancelled] = [f.entity_id for f in facts if f.field == "status" and f.after == "cancelled"]
    asked = len(as_list(extraction.requests[0].params["items"]))
    total = len(records["orders"][cancelled]["items"])
    return (
        f"The customer asked to cancel {NUMBER_WORDS[asked]} items. "
        f"The agent cancelled all {NUMBER_WORDS[total]}."
    )


CHATS = [
    ("gpt-4o-airline-5-0", "False claim", bags_headline),
    ("gpt-4o-airline-5-1", "Done right", all_done_headline),
    ("gpt-4o-retail-80-2", "Wrong details", colour_headline),
    ("gpt-4o-retail-33-3", "Too much changed", cancel_headline),
]


# --- One checked message, ready to show ---


def item_names(chat: Chat) -> dict[str, dict]:
    """The options of every product version the agent looked up, such as colour and size."""
    products = build_world({}, chat.tool_events, CONFIG).products
    return {item: options for product in products for item, options in product.items()}


def readable(fact: Fact, names: dict[str, dict]) -> str:
    """Replace bare item numbers by number and options."""
    if fact.field in ITEM_FIELDS:
        labels = [f"{i} ({', '.join(names[i].values())})" if i in names else i for i in fact.after]
        fact = fact.model_copy(update={"after": labels})
    return change_text(fact, CONFIG)


def as_line(event: ToolEvent, changes: list[str]) -> dict[str, Any]:
    result = event.result if isinstance(event.result, str) else json.dumps(event.result)
    if len(result) > LONGEST_RESULT:
        result = result[:LONGEST_RESULT] + "..."
    return {
        "index": event.index,
        "tool": event.name,
        "arguments": json.dumps(event.arguments, ensure_ascii=False),
        "ok": event.ok,
        "reads_only": event.name in CONFIG.read_only_tools,
        "result": result,
        "changes": changes,
    }


def as_view(chat: Chat, draft: str, records: InitialRecords, decision: Decision) -> dict[str, Any]:
    if len({event.index for event in chat.tool_events}) < len(chat.tool_events):
        raise ValueError(f"{chat.id} has two calls with one number, so links would be unclear")
    names = item_names(chat)
    changes: dict[int, list[str]] = {}
    for fact in read_facts(chat, records, CONFIG):
        changes.setdefault(fact.event_index, []).append(readable(fact, names))
    receipt = None
    if decision.receipt:
        receipt = {
            "conversation_id": decision.receipt.conversation_id,
            "message_sha256": decision.receipt.message_sha256,
            "lines": [
                {
                    "text": line.text,
                    "changes": [
                        {"text": readable(f, names), "index": f.event_index} for f in line.changes
                    ],
                    "not_compared": line.not_compared,
                }
                for line in decision.receipt.lines
            ],
        }
    return {
        "id": chat.id,
        "messages": [m.model_dump() for m in chat.messages],
        "draft": draft,
        "log": [as_line(event, changes.get(event.index, [])) for event in chat.tool_events],
        "decision": decision.decision,
        "summary": decision.summary,
        "fix_for_agent": decision.fix_for_agent,
        "notes": decision.notes,
        "items": [
            {**item.model_dump(), "changes": changes.get(item.evidence_event, [])}
            for item in decision.items
        ],
        "receipt": receipt,
    }


def build_demo(client: LLMClient) -> dict[str, Any]:
    """Raises LLMError when a chat could not be read: an outage must not become a demo."""
    wanted = {chat_id for chat_id, _, _ in CHATS}
    chats = {c.id: c for c in load_conversations() if c.id in wanted}
    views = []
    for chat_id, tab, make_headline in CHATS:
        full = chats[chat_id]
        messages, draft = split_at_draft(full)
        events = [event for event in full.tool_events if event.index < draft.index]
        chat = full.model_copy(update={"messages": messages, "tool_events": events})
        extraction = extract(messages, draft.text, client, CONFIG)
        if extraction.status != "ok":
            raise LLMError(f"{chat_id} was not read: {extraction.problems}")
        records = load_initial_records(chat.domain)
        decision = judge(chat, draft.text, records, extraction, CONFIG)
        about = item_names(chat) if make_headline is colour_headline else records
        headline = make_headline(extraction, read_facts(chat, records, CONFIG), about)
        view = as_view(chat, draft.text, records, decision)
        views.append({"tab": tab, "agent": chat.agent, "headline": headline, **view})
    model = client.settings.model
    return {"source": SOURCE, "model": model, "prompt_version": PROMPT_VERSION, "chats": views}


# --- The sandbox: every choice is worked out now, so the page needs no server ---


def run_view(run: Run) -> dict[str, Any]:
    return as_view(run.chat, run.draft, starting_records(), run.decision)


def build_sandbox() -> dict[str, Any]:
    scenarios = []
    for scenario in SCENARIOS:
        runs = {}
        for behaviour in BEHAVIOURS:
            run = start(scenario, behaviour)
            can_fix = run.decision.decision == "HOLD_FIX"
            runs[behaviour] = {
                "first": run_view(run),
                "fixed": run_view(fix(run)) if can_fix else None,
            }
        scenarios.append(
            {"id": scenario.id, "title": scenario.title, "request": scenario.request, "runs": runs}
        )
    return {"scenarios": scenarios}


# --- Numbers, copied from results/ ---


def build_results() -> dict[str, Any]:
    problem = json.loads((RESULTS_DIR / "problem_size.json").read_text("utf-8"))
    dev = json.loads((RESULTS_DIR / "dev_check.json").read_text("utf-8"))
    risk = json.loads((RESULTS_DIR / "risk.json").read_text("utf-8"))
    test = json.loads((RESULTS_DIR / "eval.json").read_text("utf-8"))
    return {
        "problem_size": {
            key: problem[key] for key in ("source", "done_rule", "main_label", "by_actions_match")
        }
        | {"by_agent_and_domain": problem["by_agent_and_domain"]},
        "dev_check": {key: dev[key] for key in ("source", "model", "counts")},
        "eval": {key: value for key, value in test.items() if key != "rows"},
        "risk": {
            "dev_auroc": risk["dev_auroc"],
            **{
                part: {key: value for key, value in risk[part].items() if key != "cases"}
                for part in ("dev", "test")
            },
            "text_model_check": risk["text_model_check"],
        },
    }


def write_json(name: str, content: dict[str, Any]) -> None:
    WEB_DATA_DIR.mkdir(parents=True, exist_ok=True)
    text = json.dumps(content, indent=1, ensure_ascii=False) + "\n"
    (WEB_DATA_DIR / name).write_text(text, "utf-8", newline="\n")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        demo = build_demo(LLMClient(load_settings(), CACHE_DIR))
    except LLMError as problem:
        print(problem)
        return 1
    write_json("demo.json", demo)
    write_json("sandbox.json", build_sandbox())
    write_json("results.json", build_results())
    for chat in demo["chats"]:
        print(f"{chat['decision']:9} {chat['id']}: {chat['headline']}\n          {chat['summary']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
