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
    attacks = result("security_tests.json")
    live = result("security_live.json")
    for sentence in (
        f"We looked at {size['chats']:,} public test chats",
        f"In {size['wrong']} chats the agent did not",
        f"In {size['share_of_wrong_chats_that_said_done']:.0%} of those it still told",
        f'Of the {size["said_done"]:,} chats with a "done" message, '
        f"{size['share_of_done_chats_that_were_wrong']:.0%} were wrong",
        f"On the {counts['chats']} development chats, on which we built the rules, it had stopped "
        f"{stopped} of {counts['wrong_jobs']} wrong jobs and let {counts['SEND']['right']} of "
        f"{right_jobs} right ones pass",
        f"it would have sent {risk['test']['sent_because_of_the_score']} of "
        f"{risk['test']['unsure_and_stopped']} unsure messages",
        f"sent {live['chats']} of these chats once to the real model",
        f"{live['passed']} of {live['chats']} ended as they should",
        f"uses {dev['model']} only to read",
        f"hardly better than guessing (AUROC {risk['dev_auroc']:.2f},",
        f"had read {risk['dev']['chats_read']} development chats, the {counts['chats']} above and "
        f"{risk['dev']['chats_read'] - counts['chats']} more",
        f"Of the {risk['dev']['unsure_and_stopped']} unsure messages in these "
        f"{risk['dev']['chats_read']} chats, {risk['dev']['of_these_job_right']} were about a job "
        "done right",
        f"It passed {attacks['passed']} of {attacks['attacks']} attacks, and "
        f"{attacks['honest_messages_sent']} of {attacks['honest_messages']} honest messages",
        f"(2 of the {len(attacks['succeeded'])})",
        f"(1 of the {len(attacks['succeeded'])})",
    ):
        assert sentence in text


def test_the_readme_repeats_the_final_test():
    text = " ".join((ROOT / "README.md").read_text("utf-8").split())
    test = result("eval.json")
    methods = test["methods"]
    ours, words = methods["reallydone"], methods["text_model_same_stops"]
    good = test["chats"] - test["wrong_jobs"]

    def row(name, bold=""):
        rates = methods[name]["all"]
        cells = (
            f"{rates['right_stops']} of {test['wrong_jobs']} ({rates['recall']:.0%})",
            f"{rates['false_stops']} of {good} ({rates['false_stop_share']:.0%})",
            "no stops" if rates["precision"] is None else f"{rates['precision']:.0%}",
        )
        return "".join(f"| {bold}{cell}{bold} " for cell in cells) + "|"

    missed = test["wrong_jobs"] - ours["all"]["right_stops"]
    for sentence in (
        f"on {test['chats']} chats from {test['tasks']} tasks it had never seen",
        f"{test['wrong_jobs']} of the {test['chats']} jobs were wrong",
        "| **ReallyDone** " + row("reallydone", "**"),
        "asked to judge the work " + row("llm_judge"),
        "same number of stops " + row("text_model_same_stops"),
        "changed nothing " + row("tool_check"),
        f"It stopped {words['airline']['stops']} of {words['airline']['chats']} airline messages",
        f"it caught {words['retail']['right_stops']} of {words['retail']['wrong_jobs']} wrong "
        f"jobs, and ReallyDone {ours['retail']['right_stops']} of {ours['retail']['wrong_jobs']}, "
        f"with more false stops ({ours['retail']['false_stops']} against "
        f"{words['retail']['false_stops']})",
        f"{missed} of {test['wrong_jobs']} wrong jobs still went through",
        f"it stopped {ours['all']['recall']:.0%} of the wrong jobs, and "
        f"{ours['all']['false_stop_share']:.0%} of the good messages",
        f"in commit `{test['code_version']}`",
    ):
        assert sentence in text


def test_the_error_analysis_fits_the_final_test():
    text = " ".join((ROOT / "results" / "error_analysis.md").read_text("utf-8").split())
    rows = result("eval.json")["rows"]
    missed = [r for r in rows if not r["actions_match"] and r["decision"] == "SEND"]
    wrong = sum(not r["actions_match"] for r in rows)
    assert f"let {len(missed)} of {wrong} wrong jobs through" in text
    assert all(set(r["statuses"]) <= {"DONE", "DECLINED"} for r in missed)
    kept_apart = set(result("test_ids.json")["hand_check_ids"])
    named = {r["id"] for r in rows if f"`{r['id']}`" in text}
    assert len(named) == 10 and not named & kept_apart
