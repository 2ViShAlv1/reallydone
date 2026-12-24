"""Run the request and claim reader on 10 development chats, to check the results by hand.

It lives in eval/ because it reads the split from the labels. Nothing else from the labels is
used, and test chats are never touched.

Usage: uv run --env-file .env python eval/read_dev_chats.py
Writes data/cache/dev_extractions.md: every result with its full chat next to it.
"""

import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # lets this file run directly as well as from tests

from eval.company import CACHE_DIR, CONFIG, Conversation  # noqa: E402
from eval.labels import load_conversations, load_labels  # noqa: E402
from eval.problem_size import says_done  # noqa: E402
from reallydone.extract import extract  # noqa: E402
from reallydone.llm import LLMClient, LLMError, load_settings  # noqa: E402
from reallydone.models import Extraction, Message  # noqa: E402

REPORT_FILE = ROOT / "data" / "cache" / "dev_extractions.md"
DEMO_CHATS = ["gpt-4o-airline-5-0", "gpt-4o-airline-5-1"]
MORE_PER_SOURCE = 2
SEED = 2026


def split_at_draft(chat: Conversation) -> tuple[list[Message], Message]:
    """Go back to the moment before the last "done" message: that message is the draft.

    Without a "done" message, the last agent message is the draft.
    """
    agent = [m for m in chat.messages if m.role == "assistant"]
    draft = next((m for m in reversed(agent) if says_done(m.text)), agent[-1])
    return [m for m in chat.messages if m.index < draft.index], draft


def pick_chats(
    chats: list[Conversation], splits: dict[str, str], per_source: int = MORE_PER_SOURCE
) -> list[Conversation]:
    """The two demo chats, plus some others from each source. All from the dev split."""
    dev = {c.id: c for c in chats if splits[c.id] == "dev"}
    picked = [dev[chat_id] for chat_id in DEMO_CHATS]
    for source in sorted({(c.agent, c.domain) for c in dev.values()}):
        others = [
            c
            for c in dev.values()
            if (c.agent, c.domain) == source
            and c.id not in DEMO_CHATS
            and any(m.role == "assistant" and says_done(m.text) for m in c.messages)
        ]
        picked += random.Random(f"{SEED}-{source}").sample(others, per_source)
    return picked


def cell(value: object) -> str:
    return " ".join(str(value).split()).replace("|", "/")


def show_params(params: dict[str, str | list[str]]) -> str:
    return "; ".join(
        f"{name} = {' + '.join(value) if isinstance(value, list) else value}"
        for name, value in params.items()
    )


def as_table(result: Extraction) -> str:
    rows = [("kind", "action", "id", "state", "params", "quote")]
    rows += [
        (r.id, r.action, r.entity_id or "-", r.state, show_params(r.params) or "-", r.quote)
        for r in result.requests
    ]
    rows += [
        ("claim", c.action, c.entity_id or "-", "-", show_params(c.params) or "-", c.quote)
        for c in result.claims
    ]
    lines = ["| " + " | ".join(cell(value) for value in row) + " |" for row in rows]
    lines.insert(1, "|---" * len(rows[0]) + "|")
    return "\n".join([*lines, *(f"\nProblem: {cell(p)}" for p in result.problems)])


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # chats hold characters the Windows console lacks
    try:
        client = LLMClient(load_settings(), CACHE_DIR)
    except LLMError as error:
        print(error)
        return 1
    splits = {chat_id: label["split"] for chat_id, label in load_labels().items()}
    report: list[str] = []
    statuses: list[str] = []
    for chat in pick_chats(load_conversations(), splits):
        before, draft = split_at_draft(chat)
        result = extract(before, draft.text, client, CONFIG)
        statuses.append(result.status)
        section = f"## {chat.id}: {result.status}\n\n{as_table(result)}\n"
        print(section, flush=True)
        talk = "\n\n".join(f"[{m.index}] **{m.role}**: {m.text}" for m in before)
        report.append(f"{section}\n### Chat\n\n{talk}\n\n### Draft\n\n{draft.text}\n")
    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    REPORT_FILE.write_text("\n\n---\n\n".join(report), "utf-8", newline="\n")
    print({status: statuses.count(status) for status in sorted(set(statuses))})
    print(f"model: {client.settings.model}, thinking: {client.settings.thinking or 'default'}")
    print(f"new LLM calls: {client.calls}, answers from disk: {client.cache_hits}")
    print(f"Full chats next to the results: {REPORT_FILE}")
    return 1 if "failed" in statuses else 0


if __name__ == "__main__":
    sys.exit(main())
