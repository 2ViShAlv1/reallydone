"""Load config/policy.yaml and refuse a policy that would send a message it should not."""

from functools import cache
from typing import Literal, Self

import yaml
from pydantic import model_validator

from reallydone.facts import CONFIG_DIR
from reallydone.models import DecisionName, StrictModel

Situation = Literal[
    "not_readable",
    "unrequested_change",
    "false_or_missing",
    "unsure",
    "nothing_claimed",
    "all_done",
]
MAY_SEND = ("nothing_claimed", "all_done")


class Rule(StrictModel):
    when: Situation
    then: DecisionName


class Wording(StrictModel):
    do: str
    noun: str
    words: list[str]


class FactField(StrictModel):
    name: str
    show: list[str] = []  # for values with several parts: the parts a person needs to see


class Policy(StrictModel):
    rules: list[Rule]
    use_risk_score: bool
    may_stay_unclear: list[str]
    refusal_words: list[str]
    wording: dict[str, Wording]
    param_names: dict[str, str]
    fact_fields: dict[str, FactField]

    @model_validator(mode="after")
    def never_send_a_problem(self) -> Self:
        """Every problem needs its own rule, and it must come before the first SEND."""
        first_send = next((i for i, r in enumerate(self.rules) if r.then == "SEND"), None)
        for situation in Situation.__args__:
            if situation in MAY_SEND:
                continue
            places = [i for i, rule in enumerate(self.rules) if rule.when == situation]
            if not places or (first_send is not None and places[0] > first_send):
                raise ValueError(f"'{situation}' needs a rule before the first SEND")
            if any(self.rules[i].then == "SEND" for i in places):
                raise ValueError(f"'{situation}' must never lead to SEND")
        return self


@cache
def load_policy() -> Policy:
    return Policy.model_validate(yaml.safe_load((CONFIG_DIR / "policy.yaml").read_text("utf-8")))
