"""Everything ReallyDone must know about one company, read from one YAML file.

The code knows no company. Which tools change what, how a value is compared and which words are
used all stand in the config. A config with a mistake in it is refused at the start, because a
typo that is found later could hide a problem.
"""

import json
from functools import cached_property
from pathlib import Path
from typing import Any, Literal, Self

import yaml
from pydantic import Field, ValidationError, field_validator, model_validator

from reallydone.models import StrictModel
from reallydone.policy import Policy

DEFAULTS_FILE = Path(__file__).with_name("defaults.yaml")
OTHER = "other"  # the action for everything the config does not know

Compare = Literal[
    "number",  # "3 seats", "three", "$1,000.00"
    "increase",  # how much was added to a number, not the new total
    "choice",  # one of a few fixed values, listed in `choices`
    "place",  # a code with everyday names, listed in `names`
    "id",  # must be the same id
    "free_text",  # other words are unclear, never different
    "address",
    "people",  # a list of records with first_name, last_name and dob
    "dated_codes",  # a list of records with a code and a date
    "payment",  # needs the section `payments`
    "items_given_up",  # needs the section `items`
    "items_received",
]
NEEDS_NO_FIELD = ("payment", "items_given_up", "items_received")


class ConfigError(ValueError):
    """The config cannot be used. The text says what to repair."""


class RecordKind(StrictModel):
    noun: str  # with an id, for example "order" for "order 17"
    unnamed: str  # without an id, for example "an order"


class ActionRule(StrictModel):
    """One change the company's system can make, and where the proof is found."""

    name: str
    about: str  # for the LLM prompt, as are the params
    do: str  # completes "The customer asked to ..."
    noun: str  # completes "No ... exists"
    words: list[str]  # words that show that a sentence is about this change
    params: list[str]
    tool: str
    record: str
    id_field: str
    fields: list[str]
    side_effects: list[str] = Field(default_factory=list)
    creates: bool = False  # the call makes something new, so there is no "before"
    new_id: bool = False  # what it makes gets its own id, which the customer cannot know yet
    any_id: bool = False  # customers name another record here, so do not compare the id
    evidence: Literal["record", "text"] = "record"
    count_payments: dict[str, str] = Field(default_factory=dict)  # only payments that look so
    # Where the items are: two fields with lists of ids, or one list of items that was changed.
    items_out: str | None = None
    items_in: str | None = None
    items_changed: str | None = None

    @property
    def moves_items(self) -> bool:
        return bool(self.items_out or self.items_changed)


class Param(StrictModel):
    """One detail a customer can state, and how it is compared with the record."""

    about: str
    compare: Compare
    label: str = ""  # how people read it. Without it, the name is used
    field: str = ""  # the record field. Without it, the field has the name of the param
    choices: list[str] = Field(default_factory=list)
    names: dict[str, list[str]] = Field(default_factory=dict)
    code_field: str = ""
    code_pattern: str = ""
    date_field: str = ""


class FieldLabel(StrictModel):
    name: str
    show: list[str] = Field(default_factory=list)  # of a value with many parts: what people need


class Customer(StrictModel):
    """Where the owner of a record is found."""

    record: str
    id_field: str


class Payments(StrictModel):
    history: str  # the record field with the list of payments
    method_keys: list[str]  # the names under which one payment stores its method
    method_fields: list[str] = Field(default_factory=list)  # record fields that hold a method
    kinds: dict[str, str]  # the customer's word -> the kind in the system
    card_kind: str = ""  # the kind that has brands
    brands: list[str] = Field(default_factory=list)


class Items(StrictModel):
    field: str  # the record field with the list of items
    id_pattern: str
    catalogue_tool: str = ""  # a lookup that shows all versions of a product
    synonyms: dict[str, str] = Field(default_factory=dict)


class StaleField(StrictModel):
    """A field the system forgets to update. A new entry in `proof` shows the change instead."""

    field: str
    proof: str


class PromptWords(StrictModel):
    """The places in the prompt where examples from the own company help the LLM."""

    records: str = "record"
    record_ids: str = ""
    another_way: str = ""
    param_hint: str = ""
    value_hint: str = ""


class Weight(StrictModel):
    mean: float
    spread: float  # the standard deviation in the training chats
    weight: float


class RiskModel(StrictModel):
    version: str
    limit: float  # below this risk an unsure message may go out
    intercept: float
    features: dict[str, Weight]
    training_tasks: list[str]


class Config(Policy):
    records: dict[str, RecordKind]
    actions: dict[str, ActionRule]
    params: dict[str, Param]
    read_only_tools: frozenset[str]
    fields: dict[str, FieldLabel] = Field(default_factory=dict)
    id_prefixes: list[str] = Field(default_factory=list)
    same_wish: list[list[str]] = Field(default_factory=list)
    customer: Customer | None = None
    payments: Payments | None = None
    items: Items | None = None
    stale_fields: dict[str, StaleField] = Field(default_factory=dict)
    compare_only: dict[str, list[str]] = Field(default_factory=dict)
    prompt: PromptWords = PromptWords()
    risk_model: RiskModel | None = None

    @cached_property
    def by_tool(self) -> dict[str, list[ActionRule]]:
        """One tool can stand for several actions."""
        found: dict[str, list[ActionRule]] = {}
        for rule in self.actions.values():
            found.setdefault(rule.tool, []).append(rule)
        return found

    def label(self, param: str) -> str:
        spec = self.params.get(param)
        return spec.label or param.replace("_", " ") if spec else param

    @field_validator("actions", mode="before")
    @classmethod
    def add_names(cls, actions: Any) -> Any:
        if not isinstance(actions, dict):
            return actions
        return {k: {**v, "name": k} if isinstance(v, dict) else v for k, v in actions.items()}

    @model_validator(mode="after")
    def everything_fits_together(self) -> Self:
        problems = [*self.action_problems(), *self.param_problems()]
        if not self.actions or OTHER in self.actions:
            problems.append(f"actions must not be empty, and '{OTHER}' is a reserved name")
        for names, known, place in (
            (self.may_stay_unclear, self.params, "may_stay_unclear"),
            ([n for group in self.same_wish for n in group], self.actions, "same_wish"),
            ([self.customer.record] if self.customer else [], self.records, "customer"),
        ):
            problems += [f"{place}: '{name}' is not known" for name in names if name not in known]
        if self.use_risk_score and self.risk_model is None:
            problems.append("use_risk_score needs a risk_model")
        if problems:
            raise ValueError("; ".join(problems))
        return self

    def action_problems(self) -> list[str]:
        problems = []
        for name, rule in self.actions.items():
            if rule.record not in self.records:
                problems.append(f"{name}: record '{rule.record}' is not in records")
            if rule.tool in self.read_only_tools:
                problems.append(f"{name}: tool '{rule.tool}' is also in read_only_tools")
            if rule.new_id and not rule.creates:
                problems.append(f"{name}: new_id needs creates")
            first = self.by_tool[rule.tool][0]
            if (rule.record, rule.id_field) != (first.record, first.id_field):
                problems.append(f"{name}: one tool can change only one kind of record")
            for param in rule.params:
                spec = self.params.get(param)
                if spec is None:
                    problems.append(f"{name}: param '{param}' is not in params")
                elif spec.compare not in NEEDS_NO_FIELD:
                    field = spec.field or param
                    if field not in rule.fields + rule.side_effects:
                        problems.append(f"{name}: '{field}' for param '{param}' is not in fields")
                elif spec.compare == "items_given_up" and not rule.moves_items:
                    problems.append(f"{name}: '{param}' needs items_out or items_changed")
                elif spec.compare == "items_received" and not (rule.items_in or rule.items_changed):
                    problems.append(f"{name}: '{param}' needs items_in or items_changed")
        return problems

    def param_problems(self) -> list[str]:
        problems = []
        for name, spec in self.params.items():
            missing = {
                "choice": not spec.choices and "choices",
                "place": not spec.names and "names",
                "dated_codes": not (spec.code_field and spec.code_pattern and spec.date_field)
                and "code_field, code_pattern and date_field",
                "payment": self.payments is None and "the section 'payments'",
                "items_given_up": self.items is None and "the section 'items'",
                "items_received": self.items is None and "the section 'items'",
            }.get(spec.compare)
            if missing:
                problems.append(f"param '{name}': '{spec.compare}' needs {missing}")
        return problems


def load_config(path: str | Path) -> Config:
    """Read a config. What it leaves out comes from defaults.yaml."""
    path = Path(path)
    try:
        content = read_yaml(path)
        for name in content.pop("include", []):  # a long config may be split into files
            part = read_yaml(path.parent / name)
            if twice := part.keys() & content.keys():
                raise ConfigError(f"{name} and {path.name} both have: {', '.join(sorted(twice))}")
            content |= part
        for spec in (content.get("params") or {}).values():
            if isinstance(spec, dict) and isinstance(spec.get("names"), str):
                spec["names"] = read_yaml(path.parent / spec["names"])
        if isinstance(content.get("risk_model"), str):
            file = path.parent / content["risk_model"]
            content["risk_model"] = json.loads(file.read_text("utf-8"))
        return Config.model_validate(read_yaml(DEFAULTS_FILE) | content)
    except ValidationError as error:
        lines = [
            f"- {'.'.join(map(str, e['loc'])) or 'config'}: {e['msg']}" for e in error.errors()
        ]
        raise ConfigError("\n".join([f"{path} cannot be used:", *lines])) from None
    except (OSError, yaml.YAMLError, json.JSONDecodeError, AttributeError, TypeError) as error:
        raise ConfigError(f"{path} cannot be read: {error}") from error


def read_yaml(path: Path) -> dict[str, Any]:
    content = yaml.safe_load(path.read_text("utf-8"))
    if not isinstance(content, dict):
        raise ConfigError(f"{path} must hold names with values")
    return content
