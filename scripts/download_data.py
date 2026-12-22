"""Download the tau-bench JSON files we need from one pinned commit.

Only data files and the licence are fetched. No code from that repo is downloaded or run.

First run: writes data_hashes.json. Later runs: every file must match those hashes.
Usage: uv run python scripts/download_data.py
"""

import hashlib
import json
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

COMMIT = "59a200c6d575d595120f1cb70fea53cef0632f6b"
BASE_URL = f"https://raw.githubusercontent.com/sierra-research/tau-bench/{COMMIT}/"
ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
HASH_FILE = ROOT / "scripts" / "data_hashes.json"

FILES = [
    "LICENSE",
    "historical_trajectories/gpt-4o-airline.json",
    "historical_trajectories/gpt-4o-retail.json",
    "historical_trajectories/sonnet-35-new-airline.json",
    "historical_trajectories/sonnet-35-new-retail.json",
    "tau_bench/envs/airline/data/flights.json",
    "tau_bench/envs/airline/data/reservations.json",
    "tau_bench/envs/airline/data/users.json",
    "tau_bench/envs/retail/data/orders.json",
    "tau_bench/envs/retail/data/products.json",
    "tau_bench/envs/retail/data/users.json",
]


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def fetch(path: str) -> bytes:
    with urllib.request.urlopen(BASE_URL + path, timeout=120) as response:
        return response.read()


def load_file(path: str, expected: str | None) -> bytes:
    """Use the local copy if its hash is right, otherwise download and check it."""
    local = RAW_DIR / path
    if expected and local.exists() and sha256(local.read_bytes()) == expected:
        print(f"ok (cached)  {path}")
        return local.read_bytes()
    content = fetch(path)
    if expected and sha256(content) != expected:
        raise ValueError(f"Hash mismatch for {path}: the file is not the one we pinned")
    if path.endswith(".json"):
        json.loads(content)  # a cut-off download must fail here, not later
    local.parent.mkdir(parents=True, exist_ok=True)
    local.write_bytes(content)
    print(f"downloaded   {path} ({len(content):,} bytes)")
    return content


def main() -> int:
    saved = json.loads(HASH_FILE.read_text("utf-8")) if HASH_FILE.exists() else {}
    if saved and saved["commit"] != COMMIT:
        raise ValueError("data_hashes.json belongs to a different commit")
    known = saved.get("sha256", {})
    with ThreadPoolExecutor(max_workers=4) as pool:  # the wait is network time, not CPU
        contents = pool.map(lambda path: load_file(path, known.get(path)), FILES)
        hashes = {path: sha256(content) for path, content in zip(FILES, contents, strict=True)}
    HASH_FILE.write_text(
        json.dumps({"commit": COMMIT, "sha256": hashes}, indent=2) + "\n", "utf-8", newline="\n"
    )
    print(f"{len(hashes)} files ready in {RAW_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
