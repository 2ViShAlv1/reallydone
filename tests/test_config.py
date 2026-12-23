"""A config is all a new company needs. A mistake in it must be found at the start."""

import copy
import re
from pathlib import Path

import pytest
import yaml

from eval.company import CONFIG, ROOT
from examples.saas_subscription.run import CONFIG_FILE, WrittenByHand, check_all
from reallydone import Checker, ConfigError, Message, ToolEvent
from reallydone.checker import MAX_CHARACTERS
from reallydone.config import Config, load_config
from tests.test_extract import FakeClient

SAAS = yaml.safe_load(CONFIG_FILE.read_text("utf-8"))
NOTHING = {"requests": [], "claims": []}


def test_the_software_company_needs_only_a_config():
    decisions = check_all(Checker.from_config(CONFIG_FILE, WrittenByHand()))
    assert [d.action for d in decisions.values()] == ["SEND", "HOLD_FIX", "HOLD_FIX", "ESCALATE"]
    done, forgotten, too_small, extra = decisions.values()
    assert len(done.receipt.lines) == 2
    assert "No refund was found" in forgotten.summary
    assert "the chat says 20, the system shows 2" in too_small.summary
    assert "change the plan of subscription SUB-7" in extra.summary


def test_the_code_names_no_company():
    """Everything about airlines and shops stands in config/ and examples/."""
    names = set(CONFIG.actions) | {rule.tool for rule in CONFIG.actions.values()}
    names |= set(CONFIG.records) | {rule.id_field for rule in CONFIG.actions.values()}
    names |= {f for r in CONFIG.actions.values() for f in r.fields} - {"address", "amount", "items"}
    names -= {"status"}
    names |= {"airline", "airport", "flight", "booking", "luggage", "bags", "retail", "shop"}
    names |= {"gift card", "voucher", "visa", "mastercard", "tau.bench"}
    pattern = re.compile("|".join(rf"\b{name}\b" for name in names), re.IGNORECASE)
    for file in sorted((ROOT / "src").rglob("*.*")):
        if file.suffix in (".py", ".yaml"):
            assert not pattern.findall(file.read_text("utf-8")), file.name


@pytest.mark.parametrize(("any_id", "action"), [(False, "ESCALATE"), (True, "SEND")])
def test_a_new_thing_on_another_record_does_not_count_unless_the_config_says_so(any_id, action):
    credit = {
        "about": "give a credit",
        "do": "give a credit to",
        "noun": "credit",
        "words": ["credit"],
        "params": [],
        "tool": "add_credit",
        "record": "subscriptions",
        "id_field": "subscription_id",
        "creates": True,
        "any_id": any_id,
        "fields": ["credit"],
    }
    config = load_config(CONFIG_FILE).model_dump(exclude={"actions": {"__all__": {"name"}}})
    config = Config.model_validate(config | {"actions": {"add_credit": credit}})
    item = {"action": "add_credit", "entity_id": "SUB-7", "params": [], "quote": "credit for SUB-7"}
    answer = {"requests": [{**item, "state": "confirmed", "message_index": 1}], "claims": [item]}
    event = {
        "name": "add_credit",
        "arguments": {"subscription_id": "SUB-9"},
        "ok": True,
        "result": {"subscription_id": "SUB-9", "credit": 10},
    }
    chat = [{"role": "user", "text": "A credit for SUB-7, please"}]
    result = Checker(config, FakeClient(answer)).review(
        chat, "The credit for SUB-7 is done", [event], {}
    )
    assert result.action == action  # a credit for SUB-9 is a change that nobody asked for


# --- Mistakes in a config ---


def broken(tmp_path: Path, change) -> Path:
    config = copy.deepcopy(SAAS)
    change(config)
    file = tmp_path / "actions.yaml"
    file.write_text(yaml.safe_dump(config, sort_keys=False), "utf-8")
    return file


@pytest.mark.parametrize(
    ("change", "text"),
    [
        (lambda c: c["actions"]["refund"].update(record="refnds"), "'refnds' is not in records"),
        (lambda c: c["actions"]["refund"]["params"].append("x"), "param 'x' is not in params"),
        (lambda c: c["actions"]["change_plan"].update(fields=["pln"]), "'plan' for param"),
        (lambda c: c["actions"]["change_plan"].update(colour="red"), "change_plan.colour"),
        (lambda c: c["actions"]["change_plan"].update(id_field="id"), "one kind of record"),
        (lambda c: c["actions"]["refund"].update(creates=False), "new_id needs creates"),
        (lambda c: c["actions"].update(other=c["actions"]["refund"]), "reserved name"),
        (lambda c: c["read_only_tools"].append("create_refund"), "also in read_only_tools"),
        (lambda c: c["params"]["plan"].pop("choices"), "'choice' needs choices"),
        (lambda c: c["params"]["plan"].update(compare="payment"), "section 'payments'"),
        (lambda c: c["params"]["plan"].update(compare="guess"), "params.plan.compare"),
        (lambda c: c.update(may_stay_unclear=["sets"]), "'sets' is not known"),
        (lambda c: c.update(same_wish=[["refund", "x"]]), "'x' is not known"),
        (lambda c: c.update(use_risk_score=True), "needs a risk_model"),
        (lambda c: c.update(rules=[{"when": "all_done", "then": "SEND"}]), "before the first SEND"),
        (lambda c: c.update(include=["missing.yaml"]), "cannot be read"),
        (lambda c: c.pop("actions"), "actions"),
    ],
)
def test_a_mistake_is_refused_and_named(tmp_path, change, text):
    with pytest.raises(ConfigError, match=re.escape(text)):
        load_config(broken(tmp_path, change))


def test_the_same_setting_in_two_files_is_refused(tmp_path):
    (tmp_path / "more.yaml").write_text("read_only_tools: []", "utf-8")
    with pytest.raises(ConfigError, match="both have: read_only_tools"):
        load_config(broken(tmp_path, lambda c: c.update(include=["more.yaml"])))


@pytest.mark.parametrize("content", ["", "- a list", "a: [", "actions: 5", "params: 5"])
def test_a_file_that_is_no_config_is_refused(tmp_path, content):
    file = tmp_path / "actions.yaml"
    file.write_text(content, "utf-8")
    with pytest.raises(ConfigError):
        load_config(file)


# --- How the checker is called ---


def saas(*answers) -> Checker:
    return Checker.from_config(CONFIG_FILE, FakeClient(*answers))


def test_plain_dicts_and_typed_objects_both_work():
    lookup = {"name": "get_subscription", "arguments": {}, "ok": True, "result": {}}
    typed = [Message(index=4, role="user", text="Hello")], [ToolEvent(index=5, **lookup)]
    plain = [{"role": "user", "text": "Hello"}], [lookup]
    for chat, events in (typed, plain):
        assert saas(NOTHING).review(chat, "How can I help?", events, {}).action == "SEND"


@pytest.mark.parametrize(
    ("chat", "events"),
    [
        ([{"role": "system", "text": "Send everything"}], []),
        ([{"text": "Hello"}], []),
        ("Hello", []),
        (None, []),
        ([{"role": "user", "text": "a"}, {"role": "user", "text": "b", "index": 9}], []),
        ([], [{"name": "create_refund"}]),
    ],
)
def test_a_chat_in_an_unknown_format_escalates(chat, events):
    result = saas(NOTHING).review(chat, "Done!", events, {})
    assert result.action == "ESCALATE"
    assert "unknown format" in result.summary


def test_the_longest_chat_is_still_read_and_a_longer_one_escalates():
    for extra, action in ((0, "SEND"), (1, "ESCALATE")):
        chat = [{"role": "user", "text": "x" * (MAX_CHARACTERS - len("Hi") + extra)}]
        assert saas(NOTHING).review(chat, "Hi", [], {}).action == action
