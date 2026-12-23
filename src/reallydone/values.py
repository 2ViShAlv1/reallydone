"""Compare words from a chat with values in the system. No AI, and no guessing.

Every comparison returns True (same), False (different) or None (cannot tell). None is the
honest answer for texts such as "my other card", and it never counts as a match.
"""

import re
from typing import Any

from reallydone.config import Items, Param, Payments
from reallydone.words import was_said, words

Record = dict[str, Any]
Same = bool | None
Day = tuple[int | None, int, int]  # year (None when it was not said), month, day

NUMBER_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
NUMBER_WORDS.append("ten")
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
SELF = {"me", "myself", "my", "self", "i"}
# Words that say nothing about where an address is.
ADDRESS_FILLER = set("my the new a to in at our address home default one usa us zip code".split())


def combine(results: list[Same]) -> Same:
    """All parts must fit: one difference decides, and one unclear part leaves it open."""
    if not results or False in results:
        return False if results else None
    return None if None in results else True


def number(text: str) -> float | None:
    """The one number in a text: "$1,000.00", "3 seats" and "three" all work."""
    found = {float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}
    found |= {float(NUMBER_WORDS.index(w)) for w in words(text).split() if w in NUMBER_WORDS}
    return found.pop() if len(found) == 1 else None


def same_number(text: str, actual: float) -> Same:
    stated = number(text)
    return None if stated is None else abs(stated - float(actual)) < 0.01


def dates(text: str) -> set[Day]:
    """Read 2024-05-25, May 25th 2024, 25 May and 5/25/2024 (month first, as in the US)."""
    text = text.lower()
    found: set[Day] = set()
    for year, month, day in re.findall(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", text):
        found.add((int(year), int(month), int(day)))
    for month, day, year in re.findall(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{4}))?\b", text):
        found.add((int(year) if year else None, int(month), int(day)))
    after_month = rf"\b{MONTH}\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(\d{{4}}))?"
    for month, day, year in re.findall(after_month, text):
        found.add((int(year) if year else None, MONTHS.index(month) + 1, int(day)))
    before_month = rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{MONTH}\b(?:,?\s+(\d{{4}}))?"
    for day, month, year in re.findall(before_month, text):
        found.add((int(year) if year else None, MONTHS.index(month) + 1, int(day)))
    return found


def same_day(stated: Day, actual: str) -> bool:
    year, month, day = (int(part) for part in actual.split("-"))
    return stated[1:] == (month, day) and stated[0] in (None, year)


def same_choice(text: str, actual: str, choices: list[str]) -> Same:
    """For fields with a few fixed values. A longer choice wins: "team plus" over "team"."""
    text = text.replace("_", " ")
    said = [c for c in choices if was_said(c.replace("_", " "), text)]
    said = [c for c in said if not any(c != other and c in other for other in said)]
    return said[0] == str(actual) if len(said) == 1 else None


def same_reason(text: str, actual: str) -> Same:
    """Customers explain in their own words, so other words are unclear and not different."""
    return True if was_said(actual, text) or was_said(text, actual) else None


def same_place(text: str, actual: str, places: dict[str, list[str]]) -> Same:
    """`places` holds the everyday names of each code. One name can fit several codes."""
    # A code is exact.
    codes = {code for code in places if re.search(rf"\b{re.escape(code)}\b", text)}
    named = codes or {
        code for code, names in places.items() if any(was_said(name, text) for name in names)
    }
    return actual in named if named else None


def same_dated_code(text: str, entries: list[Record], spec: Param) -> Same:
    """The stated codes and dates must all belong to entries of the record."""
    codes = {found.group() for found in re.finditer(rf"\b(?:{spec.code_pattern})\b", text)}
    stated_days = dates(text)
    if not codes and not stated_days:
        return None
    if not codes <= {e[spec.code_field] for e in entries}:
        return False
    named = [e for e in entries if e[spec.code_field] in codes] or entries
    return all(any(same_day(day, e[spec.date_field]) for e in named) for day in stated_days)


def same_person(text: str, people: list[Record], customer: Record) -> Same:
    """Find the stated person among the people. "Myself" is the owner of the record."""
    name = customer.get("name") or {}
    if name and set(words(text).split()) <= SELF:
        text = f"{name['first_name']} {name['last_name']}"
    found = [p for p in people if was_said(p["last_name"], text)]
    found = [p for p in found if was_said(p["first_name"], text)]
    if found:
        born = dates(text)
        return not born or any(same_day(day, p["dob"]) for day in born for p in found)
    # Only something that looks like a full name proves that it is another person.
    return False if re.search(r"\b[A-Z][a-z]+ [A-Z][a-z]+\b", text) else None


def same_address(text: str, actual: Record) -> Same:
    """Numbers decide, because "Apt" or "Apartment" and "TX" or "Texas" mean the same."""
    known = words(" ".join(str(value) for value in actual.values())).split()
    said = [w for w in words(text).split() if w not in ADDRESS_FILLER]
    if not said:
        return None
    if any(w.isdecimal() and w not in known for w in said):
        return False
    if all(w in known for w in said):
        return True
    street, city, zip_code = (str(actual.get(k) or "") for k in ("address1", "city", "zip"))
    exact = was_said(street, text) and (was_said(city, text) or was_said(zip_code, text))
    return True if exact else None


def same_payment(
    text: str, used: str, customer: Record, original: str | None, payments: Payments
) -> Same:
    """Is `used`, such as "paypal_123", the payment method the customer described?"""
    text = text.lower()
    any_kind = "|".join(re.escape(kind) for kind in set(payments.kinds.values()))
    if ids := re.findall(rf"\b(?:{any_kind})_\d+\b", text):
        return used in ids
    if was_said("original", text):
        return None if original is None else used == original
    methods: dict[str, Record] = customer.get("payment_methods") or {}
    # "ending in 6437", or an id without its kind. An amount such as $1500 is not a card number.
    for digits in re.findall(r"(?<![\d$.,])\d{4,}\b", text):
        # Some agents quote the first digits of the id instead of the card's last four.
        named = [
            key
            for key, method in methods.items()
            if method.get("last_four") == digits or key.rsplit("_", 1)[-1].startswith(digits)
        ]
        return used in named if named else None
    source = used.rsplit("_", 1)[0]
    if brands := [brand for brand in payments.brands if was_said(brand, text)]:
        actual_brand = methods.get(used, {}).get("brand")
        if source == payments.card_kind and actual_brand is None:
            return None
        brand_fits = actual_brand in brands
        others = [k for name, k in payments.kinds.items() if was_said(name, text)]
        return brand_fits or (source != payments.card_kind and source in others)
    kinds = [kind for name, kind in payments.kinds.items() if was_said(name, text)]
    return source in kinds if kinds else None


def fits_options(text: str, options: Record, variants: list[Record], goods: Items) -> Same:
    """Compare a description, such as "red, medium", with one item's options.

    `variants` are the options of all versions of the product. They tell us which other
    values exist: "blue" proves a difference only if blue is one of the colours.
    """
    text = re.sub(r"['’]s\b", "", text)  # the "s" in "it's" is not size S
    results: list[Same] = []
    for key, actual in options.items():
        values = {str(v[key]) for v in variants if key in v} | {str(actual)}
        said = {v for v in values if option_was_said(key, v, text, goods)}
        said = {v for v in said if not any(v != w and was_said(v, w) for w in said)}
        if said:
            results.append(None if len(said) > 1 else str(actual) in said)
    return combine(results)


def option_was_said(key: str, value: str, text: str, goods: Items) -> bool:
    if value.lower() == "none":
        return was_said(f"no {key}", text) or was_said("none", text)
    return was_said(value, text) or was_said(goods.synonyms.get(value.lower(), value), text)


def described_items(text: str, items: list[Record], goods: Items) -> list[Record]:
    """The items of a record that a text can mean: by id, or by name and then by options."""
    if ids := item_ids(text, goods):
        return [item for item in items if item["item_id"] in ids]
    if re.search(r"\b(?:all|both|everything|entire)\b", text.lower()):
        return items
    said = {singular(word) for word in words(text).split()}
    scores = [len(said & {singular(w) for w in words(item["name"]).split()}) for item in items]
    best = max(scores, default=0)
    named = [item for item, score in zip(items, scores, strict=True) if score == best and score]
    if len(named) > 1:  # two of one kind: the options tell them apart
        variants = [item["options"] for item in named]
        exact = [i for i in named if fits_options(text, i["options"], variants, goods) is True]
        return exact or named
    return named


def singular(word: str) -> str:
    return word.removesuffix("s")


def item_ids(text: str, goods: Items) -> list[str]:
    return [found.group() for found in re.finditer(rf"\b(?:{goods.id_pattern})\b", text)]
