"""Compare words from a chat with values in the system. No AI, and no guessing.

Every comparison returns True (same), False (different) or None (cannot tell). None is the
honest answer for texts such as "my other card", and it never counts as a match.
"""

import re
from functools import cache
from typing import Any

import yaml

from reallydone.extract import was_said, words
from reallydone.facts import CONFIG_DIR

Record = dict[str, Any]
Same = bool | None
Day = tuple[int | None, int, int]  # year (None when it was not said), month, day

NUMBER_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
NUMBER_WORDS.append("ten")
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
SIZES = {"xs": "extra small", "s": "small", "m": "medium", "l": "large", "xl": "extra large"}
SELF = {"me", "myself", "my", "self", "i"}
PAYMENT_KINDS = {
    "gift card": "gift_card",
    "certificate": "certificate",
    "voucher": "certificate",
    "paypal": "paypal",
    "credit card": "credit_card",
}
CARD_BRANDS = ("visa", "mastercard")
# Words that say nothing about where an address is.
ADDRESS_FILLER = set("my the new a to in at our address home default one usa us zip code".split())


def combine(results: list[Same]) -> Same:
    """All parts must fit: one difference decides, and one unclear part leaves it open."""
    if not results or False in results:
        return False if results else None
    return None if None in results else True


def number(text: str) -> float | None:
    """The one number in a text: "$1,000.00", "3 bags" and "three" all work."""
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


def same_choice(text: str, actual: str, choices: tuple[str, ...]) -> Same:
    """For fields with a few fixed values. A longer choice wins: "basic economy" over "economy"."""
    text = text.replace("_", " ")
    said = [c for c in choices if was_said(c.replace("_", " "), text)]
    said = [c for c in said if not any(c != other and c in other for other in said)]
    return said[0] == actual if len(said) == 1 else None


def same_reason(text: str, actual: str) -> Same:
    """Customers explain in their own words, so other words are unclear and not different."""
    return True if was_said(actual, text) or was_said(text, actual) else None


@cache
def load_airports() -> dict[str, list[str]]:
    return yaml.safe_load((CONFIG_DIR / "airports.yaml").read_text("utf-8"))


def same_airport(text: str, actual: str) -> Same:
    airports = load_airports()
    codes = {code for code in airports if re.search(rf"\b{code}\b", text)}  # a code is exact
    named = codes or {
        code for code, cities in airports.items() if any(was_said(city, text) for city in cities)
    }
    return actual in named if named else None


def same_flight(text: str, flights: list[Record]) -> Same:
    """The stated flight numbers and dates must all belong to the flights in the booking."""
    numbers = set(re.findall(r"\b[A-Z]{2,3}\d{1,4}\b", text))
    stated_days = dates(text)
    if not numbers and not stated_days:
        return None
    if not numbers <= {f["flight_number"] for f in flights}:
        return False
    named = [f for f in flights if f["flight_number"] in numbers] or flights
    return all(any(same_day(day, f["date"]) for f in named) for day in stated_days)


def same_passenger(text: str, passengers: list[Record], customer: Record) -> Same:
    """Find the stated person among the passengers. "Myself" is the owner of the booking."""
    name = customer.get("name") or {}
    if name and set(words(text).split()) <= SELF:
        text = f"{name['first_name']} {name['last_name']}"
    found = [p for p in passengers if was_said(p["last_name"], text)]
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


def same_payment(text: str, used: str, customer: Record, original: str | None) -> Same:
    """Is `used`, such as "credit_card_123", the payment method the customer described?"""
    text = text.lower()
    if ids := re.findall(r"\b(?:gift_card|credit_card|paypal|certificate)_\d+\b", text):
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
    if brands := [brand for brand in CARD_BRANDS if was_said(brand, text)]:
        actual_brand = methods.get(used, {}).get("brand")
        if source == "credit_card" and actual_brand is None:
            return None
        brand_fits = actual_brand in brands
        others = [k for name, k in PAYMENT_KINDS.items() if was_said(name, text)]
        return brand_fits or (source != "credit_card" and source in others)
    kinds = [kind for name, kind in PAYMENT_KINDS.items() if was_said(name, text)]
    return source in kinds if kinds else None


def fits_options(text: str, options: Record, variants: list[Record]) -> Same:
    """Compare a description, such as "red, size M", with one item's options.

    `variants` are the options of all versions of the product. They tell us which other
    values exist: "blue" proves a difference only if blue is one of the colours.
    """
    text = re.sub(r"['’]s\b", "", text)  # the "s" in "it's" is not size S
    results: list[Same] = []
    for key, actual in options.items():
        values = {str(v[key]) for v in variants if key in v} | {str(actual)}
        said = {v for v in values if option_was_said(key, v, text)}
        said = {v for v in said if not any(v != w and was_said(v, w) for w in said)}
        if said:
            results.append(None if len(said) > 1 else str(actual) in said)
    return combine(results)


def option_was_said(key: str, value: str, text: str) -> bool:
    if value.lower() == "none":
        return was_said(f"no {key}", text) or was_said("none", text)
    return was_said(value, text) or was_said(SIZES.get(value.lower(), value), text)


def described_items(text: str, items: list[Record]) -> list[Record]:
    """The items of an order that a text can mean: by id, or by name and then by options."""
    if ids := re.findall(r"\b\d{10}\b", text):
        return [item for item in items if item["item_id"] in ids]
    if re.search(r"\b(?:all|both|everything|entire)\b", text.lower()):
        return items
    said = {singular(word) for word in words(text).split()}
    scores = [len(said & {singular(w) for w in words(item["name"]).split()}) for item in items]
    best = max(scores, default=0)
    named = [item for item, score in zip(items, scores, strict=True) if score == best and score]
    if len(named) > 1:  # two T-shirts: the colour or size tells them apart
        variants = [item["options"] for item in named]
        exact = [i for i in named if fits_options(text, i["options"], variants) is True]
        return exact or named
    return named


def singular(word: str) -> str:
    return word.removesuffix("s")


def has_item_id(text: str) -> bool:
    return bool(re.search(r"\b\d{10}\b", text))
