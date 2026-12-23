"""Count how often a method was right, with a 95% range.

A "stop" means that the message does not go out. It is right when the job was wrong.
"""

import random
from collections import defaultdict
from collections.abc import Hashable, Sequence
from dataclasses import dataclass
from typing import Any

from eval.problem_size import share

ROUNDS = 2000
SEED = 2026


@dataclass(frozen=True)
class Outcome:
    """One chat and what one method did with it."""

    task: Hashable  # chats of one task are alike, so they are drawn together
    wrong: bool  # the job was wrong
    stop: bool


def rates(outcomes: Sequence[Outcome]) -> dict[str, Any]:
    wrong = sum(o.wrong for o in outcomes)
    stops = sum(o.stop for o in outcomes)
    right_stops = sum(o.stop and o.wrong for o in outcomes)
    false_stops = stops - right_stops
    good = len(outcomes) - wrong
    return {
        "chats": len(outcomes),
        "wrong_jobs": wrong,
        "stops": stops,
        "right_stops": right_stops,
        "false_stops": false_stops,
        "precision": share(right_stops, stops),
        "recall": share(right_stops, wrong),
        "false_stop_share": share(false_stops, good),
        "share_right": share(right_stops + good - false_stops, len(outcomes)),
    }


RATES = ("precision", "recall", "false_stop_share", "share_right")


def draws(tasks: Sequence[Hashable]) -> list[list[int]]:
    """Many random test sets of the same size in tasks, as positions of chats."""
    groups: dict[Hashable, list[int]] = defaultdict(list)
    for position, task in enumerate(tasks):
        groups[task].append(position)
    names = sorted(groups, key=repr)
    rng = random.Random(SEED)
    return [
        [position for name in rng.choices(names, k=len(names)) for position in groups[name]]
        for _ in range(ROUNDS)
    ]


def middle_95(values: list[float]) -> list[float] | None:
    if not values:
        return None
    ordered = sorted(values)
    last = len(ordered) - 1
    return [round(ordered[round(last * part)], 4) for part in (0.025, 0.975)]


def measure(outcomes: Sequence[Outcome]) -> dict[str, Any]:
    """The rates, and for each of them the range that covers 95% of the random test sets."""
    samples = [rates([outcomes[i] for i in draw]) for draw in draws([o.task for o in outcomes])]
    ranges = {
        # A draw without any stop has no precision, so it cannot count here.
        name: middle_95([s[name] for s in samples if s[name] is not None])
        for name in RATES
    }
    return {**rates(outcomes), "range_95": ranges}


def difference(ours: Sequence[Outcome], other: Sequence[Outcome]) -> dict[str, Any]:
    """How much more often we are right than the other method, on the same chats."""

    def gap(positions: Sequence[int]) -> float:
        def right(outcomes: Sequence[Outcome]) -> int:
            return sum(outcomes[i].stop == outcomes[i].wrong for i in positions)

        return (right(ours) - right(other)) / len(positions)

    samples = [gap(draw) for draw in draws([o.task for o in ours])]
    return {"share_right": round(gap(range(len(ours))), 4), "range_95": middle_95(samples)}
