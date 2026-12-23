"""Compare what was asked, what is claimed and what really changed. No AI here.

`match` gives every request, every claim and every unexplained change one status. It does not
decide what happens to the message: that is gate.py.
"""

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import cache
from typing import Any

from reallydone import values
from reallydone.extract import words
from reallydone.facts import ActionRule, InitialRecords, load_rules, same_value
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
from reallydone.policy import load_policy
from reallydone.values import Record, Same

Asked = RequestItem | ClaimItem
RESULTS = {True: "same", False: "different", None: "unclear"}
ITEM_ACTIONS = ("return_items", "exchange_items", "modify_order_items")
# One wish with two names. Customers say "exchange" or "change", but the system picks the name
# by whether the order was delivered. The item, its new version and the payment still decide.
SWAP_ACTIONS = ("exchange_items", "modify_order_items")


@cache
def rules_by_name() -> dict[str, ActionRule]:
    return {rule.name: rule for rules in load_rules()[0].values() for rule in rules}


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

    records: InitialRecords
    products: list[dict[str, Record]]  # per product: item id -> options

    def customer(self, change: Change) -> Record:
        """The owner of the changed record."""
        rule = rules_by_name()[change.action]
        record = self.records.get(rule.record, {}).get(change.entity_id, {})
        user_id = change.after("user_id") or record.get("user_id") or change.entity_id
        return self.records.get("users", {}).get(user_id, {})

    def first_payment(self, change: Change) -> str | None:
        """The payment method the order or booking was first paid with."""
        rule = rules_by_name()[change.action]
        record = self.records.get(rule.record, {}).get(change.entity_id, {})
        return next((method_of(entry) for entry in record.get("payment_history", [])), None)

    def order_items(self, change: Change) -> list[Record]:
        """What was in the order before the change."""
        record = self.records.get("orders", {}).get(change.entity_id, {})
        return change.before("items") or record.get("items", [])

    def variants(self, item_id: str) -> dict[str, Record]:
        return next((product for product in self.products if item_id in product), {})

    def item_label(self, item_id: str) -> str:
        """The id with its options, because "3799046073" alone tells a person nothing."""
        options = self.variants(item_id).get(item_id, {})
        return f"{item_id} ({', '.join(map(str, options.values()))})" if options else item_id


def build_world(records: InitialRecords, events: Iterable[ToolEvent]) -> World:
    """Product options are only in the catalogue answers that the agent looked up."""
    products = [
        {item_id: variant["options"] for item_id, variant in event.result["variants"].items()}
        for event in events
        if event.ok and event.name == "get_product_details" and isinstance(event.result, dict)
    ]
    return World(records, products)


def method_of(entry: Record) -> str | None:
    return entry.get("payment_id") or entry.get("payment_method_id")  # airline or retail


def group_changes(facts: list[Fact]) -> list[Change]:
    """Add up repeated updates of one record. What was changed and changed back is left out."""
    groups: dict[tuple[str, str, int | None], Change] = {}
    for fact in facts:
        # Two certificates for one customer are two changes, not one update.
        call = fact.event_index if rules_by_name()[fact.action].creates else None
        key = (fact.action, fact.entity_id, call)
        groups.setdefault(key, Change(fact.action, fact.entity_id)).facts.append(fact)
    for change in groups.values():
        undone = {
            f.field
            for f in change.facts
            if same_value(f.field, change.before(f.field), change.after(f.field))
        }
        change.facts = [f for f in change.facts if f.field not in undone]
    return [change for change in groups.values() if change.facts]


# --- Compare one stated value with one change ---


def payments_used(change: Change) -> list[str]:
    """The methods that were really charged or refunded by this change."""
    used = [
        fact.after
        for fact in change.facts
        if fact.field in ("return_payment_method_id", "exchange_payment_method_id")
    ]
    for fact in change.facts:
        if fact.field == "payment_history":
            new = [entry for entry in fact.after if entry not in (fact.before or [])]
            if change.action == "modify_order_payment":  # the old method only gets its money back
                new = [entry for entry in new if entry.get("transaction_type") == "payment"]
            used += [method_of(entry) for entry in new]
    return list(dict.fromkeys(method for method in used if method))


def moved_items(change: Change) -> tuple[list[str], list[str]]:
    """The item ids that left the customer's order, and the ids that came instead."""
    if change.action == "return_items":
        return change.after("return_items") or [], []
    if change.action == "exchange_items":
        return change.after("exchange_items") or [], change.after("exchange_new_items") or []
    old = [item["item_id"] for item in change.before("items") or []]
    new = [item["item_id"] for item in change.after("items") or []]
    return [i for i in old if i not in new], [i for i in new if i not in old]


def item_is_among(text: str, change: Change, world: World) -> Same:
    """Is the item the customer named one of the items that were given up?"""
    named = values.described_items(text, world.order_items(change))
    moved = {item["item_id"] in moved_items(change)[0] for item in named}
    if not named and any(item in text for item in moved_items(change)[0]):
        return True  # the order is unknown to us, but the id itself fits
    if not named and values.has_item_id(text):
        return False
    return moved.pop() if len(moved) == 1 else None


def new_item_is_among(text: str, change: Change, world: World) -> Same:
    """Is the item the customer wanted one of the items that came instead?"""
    new = moved_items(change)[1]
    if values.has_item_id(text):
        return any(item in text for item in new)
    known = {item["item_id"]: item["options"] for item in change.after("items") or []}
    results = []
    for item in new:
        variants = world.variants(item)
        options = variants.get(item) or known.get(item) or {}
        results.append(values.fits_options(text, options, list(variants.values())))
    if True in results:
        return True
    return None if None in results or not results else False


def compare(param: str, stated: list[str], change: Change, world: World) -> tuple[Same, str] | None:
    """Return the result and the real value in words. None means there is nothing to compare."""
    if param == "payment_method":
        used = payments_used(change)
        if not used:
            return None  # it was free, so no payment method can be wrong
        customer, original = world.customer(change), world.first_payment(change)
        results: list[Same] = []
        for method in used:
            fits = [values.same_payment(text, method, customer, original) for text in stated]
            results.append(True if True in fits else None if None in fits else False)
        return values.combine(results), " + ".join(used)

    if param in ("items", "new_items"):
        old, new = moved_items(change)
        check = item_is_among if param == "items" else new_item_is_among
        fits = [check(text, change, world) for text in stated]
        shown = [world.item_label(item) for item in (old if param == "items" else new)]
        return values.combine(fits), " + ".join(shown)

    if param == "added_baggages":
        before, after = change.before("total_baggages") or 0, change.after("total_baggages")
        if after is None:
            return None, "no new number of bags"
        return one(stated, lambda text: values.same_number(text, after - before)), str(
            after - before
        )

    if not change.has(param):
        return False, "not changed"
    actual = change.after(param)
    if param == "flights":
        shown = " + ".join(f"{f['flight_number']} on {f['date']}" for f in actual)
        return values.combine([values.same_flight(text, actual) for text in stated]), shown
    if param == "passengers":
        shown = " + ".join(f"{p['first_name']} {p['last_name']}" for p in actual)
        customer = world.customer(change)
        fits = [values.same_passenger(text, actual, customer) for text in stated]
        return values.combine(fits), shown
    if param == "address":
        shown = ", ".join(str(part) for part in actual.values() if part)
        return one(stated, lambda text: values.same_address(text, actual)), shown

    simple = {
        "amount": lambda text: values.same_number(text, actual),
        "total_baggages": lambda text: values.same_number(text, actual),
        "cabin": lambda text: values.same_choice(
            text, actual, ("basic_economy", "economy", "business")
        ),
        "flight_type": lambda text: values.same_choice(text, actual, ("one_way", "round_trip")),
        "insurance": lambda text: values.same_choice(text, actual, ("yes", "no")),
        "origin": lambda text: values.same_airport(text, actual),
        "destination": lambda text: values.same_airport(text, actual),
        "cancel_reason": lambda text: values.same_reason(text, actual),
    }
    return one(stated, simple[param]), str(actual)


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


def verdict(checks: list[ValueCheck]) -> Same:
    """The result for a whole change. An unclear value counts only if the policy says so."""
    loose = load_policy().may_stay_unclear
    results = {c.result for c in checks if not (c.result == "unclear" and c.param in loose)}
    return False if "different" in results else None if "unclear" in results else True


def distance(checks: list[ValueCheck]) -> tuple[int, int]:
    """Smaller is a better fit: first count differences, then unclear values."""
    results = [c.result for c in checks]
    return results.count("different"), results.count("unclear")


def same_id(stated: str | None, actual: str) -> bool:
    return stated is None or bare_id(stated) == bare_id(actual)


def bare_id(text: str) -> str:
    """ "#W123", "w123" and "123" are the same order. Booking ids such as "ABC123" stay whole."""
    text = words(text)
    return text[1:] if text.startswith("w") and text[1:].isdecimal() else text


def same_kind(one: str, other: str) -> bool:
    return one == other or (one in SWAP_ACTIONS and other in SWAP_ACTIONS)


def fits_record(item: Asked, change: Change) -> bool:
    if not same_kind(item.action, change.action):
        return False
    # A certificate has no id of its own, and a customer cannot know the id of a new booking.
    if item.action == "send_certificate":
        return True
    if item.action == "book_flight" and isinstance(item, RequestItem):
        return True
    return same_id(item.entity_id, change.entity_id)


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
    changes = group_changes(facts)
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
    explained: set[int] = set()
    results: dict[str, MatchItem] = {}
    pairs: list[tuple[RequestItem, Change]] = []
    waiting = without_repeats([r for r in requests if r.state in ("confirmed", "asked")])

    def pool(request: RequestItem) -> list[tuple[Change, list[ValueCheck]]]:
        found = [(c, check_values(request, c, world)) for c in changes if fits_record(request, c)]
        if request.entity_id is not None and request.action != "book_flight":
            return found
        # Without an id, take a change nobody asked for yet. One that another request already
        # explains is only good enough when nothing differs.
        fresh = [(c, checks) for c, checks in found if id(c) not in explained]
        return fresh or [(c, checks) for c, checks in found if verdict(checks) is not False]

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
        if request.action == "other":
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
        result = verdict(checks)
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


def without_repeats(requests: list[RequestItem]) -> list[RequestItem]:
    """The same change asked twice needs to be done only once."""
    unique: dict[str, RequestItem] = {}
    for request in requests:
        params = json.dumps(request.params, sort_keys=True).lower()
        key = f"{request.action} {bare_id(request.entity_id or '')} {params}"
        # Keep the confirmed one, because a missing change matters more there.
        if key not in unique or unique[key].state == "asked":
            unique[key] = request
    return list(unique.values())


def find_extra_items(
    pairs: list[tuple[RequestItem, Change]], results: dict[str, MatchItem], world: World
) -> None:
    """Sending back one item too many is a wrong detail, even if all named items are included.

    Several requests can share one change, so an item is extra only if none of them names it.
    """
    for change in {id(c): c for _, c in pairs}.values():
        if change.action not in ITEM_ACTIONS:
            continue
        requests = [r for r, c in pairs if c is change]
        texts = [as_list(r.params.get("items", [])) for r in requests]
        named = [
            values.described_items(text, world.order_items(change))
            for part in texts
            for text in part
        ]
        if not all(texts) or not all(named):
            continue  # someone did not say which items, so we cannot call one of them extra
        wanted = {item["item_id"] for group in named for item in group}
        extra = [item for item in moved_items(change)[0] if item not in wanted]
        item = results[requests[0].id]
        if extra and item.status == "DONE":
            item.status = "WRONG_DETAILS"
            item.checks = [c for c in item.checks if c.param != "items"] + [
                ValueCheck(
                    param="items",
                    stated=" + ".join(text for part in texts for text in part),
                    actual=" + ".join(moved_items(change)[0]),
                    result="different",
                )
            ]


def match_declined(
    request: RequestItem, changes: list[Change], explained: set[int], world: World
) -> MatchItem:
    for change in changes:
        if id(change) in explained or not fits_record(request, change):
            continue
        checks = check_values(request, change, world)
        if verdict(checks) is not False:
            explained.add(id(change))
            note = "The agent refused this in the chat, but the system shows that it was changed."
            return result_item(request, "UNSURE", change, checks, note)
    return result_item(request, "DECLINED")


def match_claim(claim: ClaimItem, changes: list[Change], world: World) -> MatchItem:
    """A claim is true only if a real change supports it with every value it states."""
    if claim.action == "other":
        return result_item(claim, "UNSURE", note="This kind of claim is not supported.")
    found = [(c, check_values(claim, c, world)) for c in changes if fits_record(claim, c)]
    if not found:
        return result_item(claim, "FALSE_CLAIM")
    change, checks = min(found, key=lambda pair: distance(pair[1]))
    status: Status = {True: "DONE", False: "FALSE_CLAIM", None: "UNSURE"}[verdict(checks)]
    return result_item(claim, status, change, checks)
