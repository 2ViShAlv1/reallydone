"""Every number in the README must be the one in results/."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def result(name):
    return json.loads((ROOT / "results" / name).read_text("utf-8"))


def test_the_readme_repeats_the_saved_numbers():
    text = " ".join((ROOT / "README.md").read_text("utf-8").split())
    size = result("problem_size.json")["by_actions_match"]
    dev = result("dev_check.json")
    counts = dev["counts"]
    risk = result("risk.json")
    stopped = counts["HOLD_FIX"]["right"] + counts["ESCALATE"]["right"]
    right_jobs = counts["chats"] - counts["wrong_jobs"]
    for sentence in (
        f"We looked at {size['chats']:,} public test chats",
        f"In {size['wrong']} chats the agent did not",
        f"In {size['share_of_wrong_chats_that_said_done']:.0%} of those it still told",
        f'Of the {size["said_done"]:,} chats with a "done" message, '
        f"{size['share_of_done_chats_that_were_wrong']:.0%} were wrong",
        f"On {counts['chats']} development chats it stopped {stopped} of {counts['wrong_jobs']} "
        f"wrong jobs and let {counts['SEND']['right']} of {right_jobs} right ones pass",
        f"uses {dev['model']} only to read",
        f"hardly better than guessing (AUROC {risk['dev_auroc']:.2f},",
        f"of {risk['dev']['unsure_and_stopped']} unsure messages "
        f"{risk['dev']['of_these_job_right']} were about a job done right",
    ):
        assert sentence in text
