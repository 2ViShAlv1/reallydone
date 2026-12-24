"""The test company: its config, its starting records, and what a recorded chat looks like.

The checker in src/ knows none of this. It holds no labels.
"""

import json
from pathlib import Path
from typing import Literal

from reallydone.config import load_config
from reallydone.facts import InitialRecords
from reallydone.models import Chat

ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = ROOT / "config"
CONFIG = load_config(CONFIG_DIR / "actions.yaml")
RISK_MODEL_FILE = CONFIG_DIR / "risk_model.json"
CACHE_DIR = ROOT / "data" / "cache" / "llm"  # saved LLM answers. All customers are simulated
RECORDS_DIR = ROOT / "data" / "raw" / "tau_bench" / "envs"

Domain = Literal["airline", "retail"]
RECORD_FILES: dict[Domain, list[str]] = {
    "airline": ["reservations", "users"],
    "retail": ["orders", "users"],
}


class Conversation(Chat):
    """A recorded chat, and where it comes from."""

    agent: str  # which AI model played the agent
    domain: Domain
    task_id: int
    trial: int


def load_initial_records(domain: Domain, folder: Path = RECORDS_DIR) -> InitialRecords:
    """Load the company records as they were before any chat started."""
    return {
        kind: json.loads((folder / domain / "data" / f"{kind}.json").read_text("utf-8"))
        for kind in RECORD_FILES[domain]
    }
