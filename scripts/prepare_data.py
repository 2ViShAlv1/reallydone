"""Turn the raw tau-bench logs into clean chats, with the answers locked away separately.

Writes:
  data/processed/conversations.jsonl  what a real checker could see
  data/labels/labels.jsonl            reward, correct actions and split (only eval/ may read it)
Both files share the conversation id.

Usage: uv run python scripts/prepare_data.py
"""

import json
import random
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # lets this file run directly as well as from tests

from eval.company import Conversation  # noqa: E402
from reallydone.models import Message, ToolEvent  # noqa: E402

RAW_DIR = ROOT / "data" / "raw" / "historical_trajectories"
CONVERSATIONS_FILE = ROOT / "data" / "processed" / "conversations.jsonl"
LABELS_FILE = ROOT / "data" / "labels" / "labels.jsonl"

SOURCES = [
    ("gpt-4o", "airline"),
    ("gpt-4o", "retail"),
    ("sonnet-35-new", "airline"),
    ("sonnet-35-new", "retail"),
]

# Tools that change company records. Everything else only reads, thinks or hands over.
WRITE_TOOLS = {
    "book_reservation",
    "cancel_pending_order",
    "cancel_reservation",
    "exchange_delivered_order_items",
    "modify_pending_order_address",
    "modify_pending_order_items",
    "modify_pending_order_payment",
    "modify_user_address",
    "return_delivered_order_items",
    "send_certificate",
    "update_reservation_baggages",
    "update_reservation_flights",
    "update_reservation_passengers",
}

SPLIT_SEED = 2026
SPLIT_SHARES = {"train": 0.60, "dev": 0.15, "test": 0.25}
# We build and tune on this customer's chats (the demo), so they must never be test data.
DEV_CUSTOMERS = {("airline", "omar_rossi_1241")}

# Sonnet logs repeat each tool call as XML inside the message. Customers never see that.
TOOL_XML = re.compile(r"<(?:\w+:)?function_calls>.*?(?:</(?:\w+:)?function_calls>|\Z)", re.DOTALL)
STOP_MARKER = "###STOP###"  # added by the customer simulator to end the chat
CERTIFICATE = re.compile(
    r"Certificate (?P<certificate_id>\S+) added to user (?P<user_id>\S+)"
    r" with amount (?P<amount>\d+(?:\.\d+)?)\.?"
)

TaskKey = tuple[str, int]


def parse_arguments(arguments: str | dict[str, Any]) -> dict[str, Any]:
    """GPT-4o logs store arguments as a JSON string, Sonnet logs as a dict."""
    return json.loads(arguments) if isinstance(arguments, str) else arguments


def parse_result(tool: str, text: str) -> Any:
    """Return a record when the text holds one. Text we cannot parse is kept as it is."""
    if tool == "send_certificate" and (match := CERTIFICATE.fullmatch(text.strip())):
        return {**match.groupdict(), "amount": float(match["amount"])}
    if text.startswith(("{", "[")):
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text
    return text


def visible_text(content: str | None) -> str:
    """Keep only the words the other person would really see."""
    return TOOL_XML.sub("", content or "").replace(STOP_MARKER, "").strip()


def read_answer(log: list[dict[str, Any]], position: int, call_id: str) -> str:
    """The answer follows its call directly. Sonnet logs reuse ids, so an id alone is not enough."""
    answer = log[position]
    if answer["role"] != "tool" or answer["tool_call_id"] != call_id:
        raise ValueError(f"No answer found for tool call {call_id}")
    return answer["content"] or ""


def build_conversation(raw: dict[str, Any], agent: str, domain: str) -> Conversation:
    """Copy only the chat and the tool log. `reward` and `info` are never touched here."""
    messages: list[Message] = []
    events: list[ToolEvent] = []
    log = raw["traj"]
    for index, entry in enumerate(log):
        if entry["role"] not in ("user", "assistant"):
            continue  # the system prompt is company policy, not part of the chat
        if text := visible_text(entry["content"]):
            messages.append(Message(index=index, role=entry["role"], text=text))
        for offset, call in enumerate(entry.get("tool_calls") or [], start=1):
            name, result = call["function"]["name"], read_answer(log, index + offset, call["id"])
            events.append(
                ToolEvent(
                    index=index,
                    name=name,
                    arguments=parse_arguments(call["function"]["arguments"]),
                    ok=not result.startswith("Error"),
                    result=parse_result(name, result),
                )
            )
    return Conversation(
        id=f"{agent}-{domain}-{raw['task_id']}-{raw['trial']}",
        agent=agent,
        domain=domain,
        task_id=raw["task_id"],
        trial=raw["trial"],
        messages=messages,
        tool_events=events,
    )


def build_label(raw: dict[str, Any], conversation_id: str, domain: str, split: str) -> dict:
    task = raw["info"]["task"]
    details = (raw["info"]["reward_info"] or {}).get("info") or {}
    return {
        "id": conversation_id,
        "domain": domain,
        "task_id": raw["task_id"],
        "split": split,
        "reward": raw["reward"],
        # Which benchmark check decided the reward: "actions", "outputs", or None if unfinished.
        "reward_check": next((k[2:] for k in ("r_actions", "r_outputs") if k in details), None),
        "gold_writes": [
            {"name": a["name"], "arguments": a["kwargs"]}
            for a in task["actions"]
            if a["name"] in WRITE_TOOLS
        ],
    }


def split_tasks(customers: dict[TaskKey, str], seed: int = SPLIT_SEED) -> dict[TaskKey, str]:
    """Give every task a split, keeping all tasks of one customer together.

    Many tasks are the same request in slightly different words for the same customer.
    Splitting by task alone would put near-copies of training tasks into the test set.
    Each domain is split on its own, so the airline and retail mix stays similar.
    """
    splits: dict[TaskKey, str] = {}
    for domain in sorted({domain for domain, _ in customers}):
        groups: dict[str, list[TaskKey]] = defaultdict(list)
        for key in sorted(k for k in customers if k[0] == domain):
            groups[customers[key]].append(key)
        total = sum(len(tasks) for tasks in groups.values())
        room = {name: share * total for name, share in SPLIT_SHARES.items()}

        names = sorted(groups)
        random.Random(f"{seed}-{domain}").shuffle(names)
        # Pinned customers first, then big groups, which are the hardest to fit.
        names.sort(key=lambda n: ((domain, n) not in DEV_CUSTOMERS, -len(groups[n])))
        for name in names:
            pinned = (domain, name) in DEV_CUSTOMERS
            split = "dev" if pinned else max(room, key=lambda s: room[s] / SPLIT_SHARES[s])
            room[split] -= len(groups[name])
            splits.update(dict.fromkeys(groups[name], split))
    return splits


def write_jsonl(path: Path, rows: Iterable[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as file:
        file.writelines(row + "\n" for row in rows)


def main() -> int:
    raws = []
    for agent, domain in SOURCES:
        chats = json.loads((RAW_DIR / f"{agent}-{domain}.json").read_text("utf-8"))
        raws += [(raw, agent, domain) for raw in chats]

    splits = split_tasks({(d, r["task_id"]): r["info"]["task"]["user_id"] for r, _, d in raws})
    conversations = [build_conversation(*item) for item in raws]
    labels = [
        build_label(raw, conversation.id, domain, splits[domain, raw["task_id"]])
        for (raw, _, domain), conversation in zip(raws, conversations, strict=True)
    ]
    write_jsonl(CONVERSATIONS_FILE, (c.model_dump_json() for c in conversations))
    write_jsonl(LABELS_FILE, (json.dumps(label) for label in labels))

    print(f"{len(conversations)} chats, {len(splits)} tasks")
    print(f"reward = 0: {sum(label['reward'] == 0 for label in labels)}")
    print("tasks per split:", dict(sorted(Counter((k[0], s) for k, s in splits.items()).items())))
    print("chats per split:", dict(Counter(label["split"] for label in labels)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
