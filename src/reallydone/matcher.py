"""Compare what was asked, what is claimed and what really changed. No AI here.

`match` gives every request, every claim and every unexplained change one status. It does not
decide what happens to the message: that is gate.py.
"""

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from reallydone import values
from reallydone.config import OTHER, Config, Param
from reallydone.facts import InitialRecords, same_value
from reallydone.models import (
    ClaimItem,
    Extraction,
    Fact,
    MatchItem,
    RequestItem,
    Status,
    ToolEvent,
    ValueCheck,
)
from reallydone.values import Record, Same
from reallydone.words import words

Asked = RequestItem | ClaimItem
RESULTS = {True: "same", False: "different", None: "unclear"}


@dataclass
class Change:
    """Everything one action really changed on one record, with several calls added up."""

    action: str
    entity_id: str
    facts: list[Fact] = field(default_factory=list)

    def before(self, name: str) -> Any:
        return next((f.before for f in self.facts if f.field == name), None)

    def after(self, name: str) -> Any:
        return next((f.after for f in reversed(self.facts) if f.field == name), None)

    def has(self, name: str) -> bool:
        return any(f.field == name for f in self.facts)


@dataclass
class World:
    """The company data that is needed to understand the customer's words."""

    config: Config
    records: InitialRecords
    products: list[dict[str, Record]]  # per product: item id -> options

    def customer(self, change: Change) -> Record:
        """The owner of the changed record."""
        owner = self.config.customer
        if owner is None:
            return {}
        record = self.record(change)
        owner_id = change.after(owner.id_field) or record.get(owner.id_field) or change.entity_id
        return self.records.get(owner.record, {}).get(owner_id, {})

    def record(self, change: Change) -> Record:
        """The changed record as it was before the chat."""
        kind = self.config.actions[change.action].record
        return self.records.get(kind, {}).get(change.entity_id, {})

    def first_payment(self, change: Change) -> str | None:
        """The payment method the record was first paid with."""
        paid = self.record(change).get(self.config.payments.history, [])
        return next((method_of(entry, self.config) for entry in paid), None)

    def items_before(self, change: Change) -> list[Record]:
        field = self.config.items.field
        return change.before(field) or self.record(change).get(field, [])

    def variants(self, item_id: str) -> dict[str, Record]:
        return next((product for product in self.products if item_id in product), {})

    def item_label(self, item_id: str) -> str:
        """The id with its options, because a number alone tells a person nothing."""
        options = self.variants(item_id).get(item_id, {})
        return f"{item_id} ({', '.join(map(str, options.values()))})" if options else item_id


def build_world(records: InitialRecords, events: Iterable[ToolEvent], config: Config) -> World:
    """Product options are only in the catalogue answers that the agent looked up."""
    tool = config.items.catalogue_tool if config.items else ""
    products = [
        {item_id: variant["options"] for item_id, variant in event.result["variants"].items()}
        for event in events
        if event.ok and event.name == tool and isinstance(event.result, dict)
    ]
    return World(config, records, products)


def method_of(entry: Record, config: Config) -> str | None:
    return next((entry[key] for key in config.payments.method_keys if entry.get(key)), None)


def group_changes(facts: list[Fact], config: Config) -> list[Change]:
    """Add up repeated updates of one record. What was changed and changed back is left out."""
    groups: dict[tuple[str, str, int | None], Change] = {}
    for fact in facts:
        # Two new things for one customer are two changes, not one update.
        call = fact.event_index if config.actions[fact.action].creates else None
        key = (fact.action, fact.entity_id, call)
        groups.setdefault(key, Change(fact.action, fact.entity_id)).facts.append(fact)
    for change in groups.values():
        undone = {
            f.field
            for f in change.facts
            if same_value(f.field, change.before(f.field), change.after(f.field), config)
        }
        change.facts = [f for f in change.facts if f.field not in undone]
    return [change for change in groups.values() if change.facts]


# --- Compare one stated value with one change ---


def payments_used(change: Change, config: Config) -> list[str]:
    """The methods that were really charged or refunded by this change."""
    used = [fact.after for fact in change.facts if fact.field in config.payments.method_fields]
    wanted = config.actions[change.action].count_payments
    for fact in change.facts:
        if fact.field == config.payments.history:
            new = [entry for entry in fact.after if entry not in (fact.before or [])]
            new = [e for e in new if all(e.get(key) == value for key, value in wanted.items())]
            used += [method_of(entry, config) for entry in new]
    return list(dict.fromkeys(method for method in used if method))


def moved_items(change: Change, config: Config) -> tuple[list[str], list[str]]:
    """The item ids that the customer gave up, and the ids that came instead."""
    rule = config.actions[change.action]
    if rule.items_out:
        received = change.after(rule.items_in) if rule.items_in else None
        return change.after(rule.items_out) or [], received or []
    old = [item["item_id"] for item in change.before(rule.items_changed) or []]
    new = [item["item_id"] for item in change.after(rule.items_changed) or []]
    return [i for i in old if i not in new], [i for i in new if i not in old]


def item_is_among(text: str, change: Change, world: World) -> Same:
    """Is the item the customer named one of the items that were given up?"""
    goods, given_up = world.config.items, moved_items(change, world.config)[0]
    named = values.described_items(text, world.items_before(change), goods)
    moved = {item["item_id"] in given_up for item in named}
    if not named and any(item in text for item in given_up):
        return True  # the record is unknown to us, but the id itself fits
    if not named and values.item_ids(text, goods):
        return False
    return moved.pop() if len(moved) == 1 else None


def new_item_is_among(text: str, change: Change, world: World) -> Same:
    """Is the item the customer wanted one of the items that came instead?"""
    goods, new = world.config.items, moved_items(change, world.config)[1]
    if values.item_ids(text, goods):
        return any(item in text for item in new)
    known = {item["item_id"]: item["options"] for item in change.after(goods.field) or []}
    results = []
    for item in new:
        variants = world.variants(item)
        options = variants.get(item) or known.get(item) or {}
        results.append(values.fits_options(text, options, list(variants.values()), goods))
    if True in results:
        return True
    return None if None in results or not results else False


def compare(param: str, stated: list[str], change: Change, world: World) -> tuple[Same, str] | None:
    """Return the result and the real value in words. None means there is nothing to compare."""
    config, spec = world.config, world.config.params[param]
    if spec.compare == "payment":
        used = payments_used(change, config)
        if not used:
            return None  # it was free, so no payment method can be wrong
        customer, original = world.customer(change), world.first_payment(change)
        results: list[Same] = []
        for method in used:
            fits = [
                values.same_payment(text, method, customer, original, config.payments)
                for text in stated
            ]
            results.append(True if True in fits else None if None in fits else False)
        return values.combine(results), " + ".join(used)

    if spec.compare in ("items_given_up", "items_received"):
        given_up = spec.compare == "items_given_up"
        check = item_is_among if given_up else new_item_is_among
        fits = [check(text, change, world) for text in stated]
        moved = moved_items(change, config)[0 if given_up else 1]
        shown = [world.item_label(item) for item in moved]
        return values.combine(fits), " + ".join(shown)

    name = spec.field or param
    actual = change.after(name)
    if spec.compare == "increase":
        if actual is None:
            return None, "no new number"
        added = actual - (change.before(name) or 0)
        return one(stated, lambda text: values.same_number(text, added)), str(added)

    if not change.has(name):
        return False, "not changed"
    if spec.compare == "dated_codes":
        shown = " + ".join(f"{e[spec.code_field]} on {e[spec.date_field]}" for e in actual)
        fits = [values.same_dated_code(text, actual, spec) for text in stated]
        return values.combine(fits), shown
    if spec.compare == "people":
        shown = " + ".join(f"{p['first_name']} {p['last_name']}" for p in actual)
        customer = world.customer(change)
        fits = [values.same_person(text, actual, customer) for text in stated]
        return values.combine(fits), shown
    if spec.compare == "address":
        shown = ", ".join(str(part) for part in actual.values() if part)
        return one(stated, lambda text: values.same_address(text, actual)), shown
    return one(stated, lambda text: same_simple(text, actual, spec, config)), str(actual)


def same_simple(text: str, actual: Any, spec: Param, config: Config) -> Same:
    """Compare a value that is one number or one word in the record."""
    if spec.compare == "number":
        return values.same_number(text, actual)
    if spec.compare == "choice":
        return values.same_choice(text, actual, spec.choices)
    if spec.compare == "place":
        return values.same_place(text, actual, spec.names)
    if spec.compare == "id":
        return bare_id(text, config) == bare_id(str(actual), config)
    return values.same_reason(text, str(actual))


def one(stated: list[str], check: Any) -> Same:
    """For a value that can only exist once: two different answers cannot be compared."""
    return check(stated[0]) if len(stated) == 1 else None


def as_list(value: str | list[str]) -> list[str]:
    return value if isinstance(value, list) else [value]


def check_values(item: Asked, change: Change, world: World) -> list[ValueCheck]:
    """Compare every value that was said in the chat. What was not said is not judged."""
    checks = []
    for param, value in item.params.items():
        stated = as_list(value)
        if (answer := compare(param, stated, change, world)) is not None:
            result, actual = answer
            checks.append(
                ValueCheck(
                    param=param, stated=" + ".join(stated), actual=actual, result=RESULTS[result]
                )
            )
    return checks


# --- Find the change that belongs to a request or claim ---


def verdict(checks: list[ValueCheck], config: Config) -> Same:
    """The result for a whole change. An unclear value counts, unless the config says no."""
    loose = config.may_stay_unclear
    results = {c.result for c in checks if not (c.result == "unclear" and c.param in loose)}
    return False if "different" in results else None if "unclear" in results else True


def distance(checks: list[ValueCheck]) -> tuple[int, int]:
    """Smaller is a better fit: first count differences, then unclear values."""
    results = [c.result for c in checks]
    return results.count("different"), results.count("unclear")


def same_id(stated: str | None, actual: str, config: Config) -> bool:
    return stated is None or bare_id(stated, config) == bare_id(actual, config)


def bare_id(text: str, config: Config) -> str:
    """With the prefix "W", the ids "#W123", "w123" and "123" are the same. "WX12" stays whole."""
    text = words(text)
    for prefix in config.id_prefixes:
        rest = text.removeprefix(prefix.lower())
        if rest != text and rest.isdecimal():
            return rest
    return text


def same_kind(one: str, other: str, config: Config) -> bool:
    """`same_wish` joins actions that customers do not tell apart. The details still decide."""
    return one == other or any(one in group and other in group for group in config.same_wish)


def fits_record(item: Asked, change: Change, config: Config) -> bool:
    if not same_kind(item.action, change.action, config):
        return False
    rule = config.actions[item.action]
    if rule.any_id or (rule.new_id and isinstance(item, RequestItem)):
        return True
    return same_id(item.entity_id, change.entity_id, config)


def result_item(
    item: Asked,
    status: Status,
    change: Change | None = None,
    checks: list[ValueCheck] | None = None,
    note: str | None = None,
) -> MatchItem:
    return MatchItem(
        kind="request" if isinstance(item, RequestItem) else "claim",
        action=item.action,
        entity_id=item.entity_id or (change.entity_id if change else None),
        params=item.params,
        status=status,
        checks=checks or [],
        facts=change.facts if change else [],
        note=note,
    )


def match(extraction: Extraction, facts: list[Fact], world: World) -> list[MatchItem]:
    """Give a status to every request, every claim and every change nobody asked for."""
    changes = group_changes(facts, world.config)
    items, explained = match_requests(extraction.requests, changes, world)
    items += [match_claim(claim, changes, world) for claim in extraction.claims]
    items += [
        MatchItem(
            kind="change",
            action=change.action,
            entity_id=change.entity_id,
            params={},
            status="UNREQUESTED",
            checks=[],
            facts=change.facts,
        )
        for change in changes
        if id(change) not in explained
    ]
    return items


def match_requests(
    requests: list[RequestItem], changes: list[Change], world: World
) -> tuple[list[MatchItem], set[int]]:
    """Return the items, and the id() of every change that a request explains."""
    config = world.config
    explained: set[int] = set()
    results: dict[str, MatchItem] = {}
    pairs: list[tuple[RequestItem, Change]] = []
    waiting = [r for r in requests if r.state in ("confirmed", "asked")]
    waiting = without_repeats(waiting, config)

    def pool(request: RequestItem) -> list[tuple[Change, list[ValueCheck]]]:
        fitting = [c for c in changes if fits_record(request, c, config)]
        found = [(c, check_values(request, c, world)) for c in fitting]
        makes_new_id = request.action != OTHER and config.actions[request.action].new_id
        if request.entity_id is not None and not makes_new_id:
            return found
        # Without an id, take a change nobody asked for yet. One that another request already
        # explains is only good enough when nothing differs.
        fresh = [(c, checks) for c, checks in found if id(c) not in explained]
        return fresh or [(c, checks) for c, checks in found if verdict(checks, config) is not False]

    while waiting:
        # Requests with an id go first, then the one with the best fit, so that a vague request
        # never takes the change that belongs to a clear one.
        options = {r.id: pool(r) for r in waiting}
        request = min(
            waiting,
            key=lambda r: (
                r.entity_id is None,
                min((distance(checks) for _, checks in options[r.id]), default=(99, 99)),
            ),
        )
        waiting.remove(request)
        found = options[request.id]
        if request.action == OTHER:
            note = "This kind of change is not supported."
            results[request.id] = result_item(request, "UNSURE", note=note)
            continue
        if not found:
            asked = request.state == "asked"
            note = "The customer asked for this, but it was neither agreed nor refused."
            results[request.id] = result_item(
                request, "UNSURE" if asked else "MISSING", note=note if asked else None
            )
            continue
        best = min(distance(checks) for _, checks in found)
        close = [(c, checks) for c, checks in found if distance(checks) == best]
        change, checks = close[0]
        result = verdict(checks, config)
        if len(close) > 1 and result is not False:
            explained |= {id(c) for c, _ in close}
            note = "Several changes fit, and the chat does not say which record is meant."
            results[request.id] = result_item(request, "UNSURE", change, checks, note)
            continue
        explained.add(id(change))
        pairs.append((request, change))
        status: Status = {True: "DONE", False: "WRONG_DETAILS", None: "UNSURE"}[result]
        results[request.id] = result_item(request, status, change, checks)

    find_extra_items(pairs, results, world)
    for request in requests:
        if request.state == "declined":
            results[request.id] = match_declined(request, changes, explained, world)
    return [results[r.id] for r in requests if r.id in results], explained


def without_repeats(requests: list[RequestItem], config: Config) -> list[RequestItem]:
    """The same change asked twice needs to be done only once."""
    unique: dict[str, RequestItem] = {}
    for request in requests:
        params = json.dumps(request.params, sort_keys=True).lower()
        key = f"{request.action} {bare_id(request.entity_id or '', config)} {params}"
        # Keep the confirmed one, because a missing change matters more there.
        if key not in unique or unique[key].state == "asked":
            unique[key] = request
    return list(unique.values())


def find_extra_items(
    pairs: list[tuple[RequestItem, Change]], results: dict[str, MatchItem], world: World
) -> None:
    """Giving up one item too many is a wrong detail, even if all named items are included.

    Several requests can share one change, so an item is extra only if none of them names it.
    """
    config = world.config
    for change in {id(c): c for _, c in pairs}.values():
        rule = config.actions[change.action]
        name = next((p for p in rule.params if config.params[p].compare == "items_given_up"), None)
        if name is None:
            continue
        given_up = moved_items(change, config)[0]
        requests = [r for r, c in pairs if c is change]
        texts = [as_list(r.params.get(name, [])) for r in requests]
        named = [
            values.described_items(text, world.items_before(change), config.items)
            for part in texts
            for text in part
        ]
        if not all(texts) or not all(named):
            continue  # someone did not say which items, so we cannot call one of them extra
        wanted = {item["item_id"] for group in named for item in group}
        extra = [item for item in given_up if item not in wanted]
        item = results[requests[0].id]
        if extra and item.status == "DONE":
            item.status = "WRONG_DETAILS"
            item.checks = [c for c in item.checks if c.param != name] + [
                ValueCheck(
                    param=name,
                    stated=" + ".join(text for part in texts for text in part),
                    actual=" + ".join(given_up),
                    result="different",
                )
            ]


def match_declined(
    request: RequestItem, changes: list[Change], explained: set[int], world: World
) -> MatchItem:
    for change in changes:
        if id(change) in explained or not fits_record(request, change, world.config):
            continue
        checks = check_values(request, change, world)
        if verdict(checks, world.config) is not False:
            explained.add(id(change))
            note = "The agent refused this in the chat, but the system shows that it was changed."
            return result_item(request, "UNSURE", change, checks, note)
    return result_item(request, "DECLINED")


def match_claim(claim: ClaimItem, changes: list[Change], world: World) -> MatchItem:
    """A claim is true only if a real change supports it with every value it states."""
    if claim.action == OTHER:
        return result_item(claim, "UNSURE", note="This kind of claim is not supported.")
    fitting = [c for c in changes if fits_record(claim, c, world.config)]
    found = [(c, check_values(claim, c, world)) for c in fitting]
    if not found:
        return result_item(claim, "FALSE_CLAIM")
    change, checks = min(found, key=lambda pair: distance(pair[1]))
    status: Status = {True: "DONE", False: "FALSE_CLAIM", None: "UNSURE"}[
        verdict(checks, world.config)
    ]
    return result_item(claim, status, change, checks)
