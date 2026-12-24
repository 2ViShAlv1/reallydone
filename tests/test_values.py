"""True = same, False = different, None = cannot tell. None must never look like a match."""

import pytest

from eval.company import CONFIG
from reallydone import values

CUSTOMER = {
    "name": {"first_name": "Mia", "last_name": "Li"},
    "payment_methods": {
        "credit_card_4421486": {"source": "credit_card", "brand": "visa", "last_four": "7447"},
        "credit_card_9513926": {
            "source": "credit_card",
            "brand": "mastercard",
            "last_four": "2478",
        },
        "gift_card_7091239": {"source": "gift_card"},
    },
}
ADDRESS = {
    "address1": "921 Park Avenue",
    "address2": "Suite 892",
    "city": "Chicago",
    "state": "IL",
    "country": "USA",
    "zip": "60612",
}
FLIGHTS = [
    {"flight_number": "HAT056", "date": "2024-05-25"},
    {"flight_number": "HAT138", "date": "2024-05-26"},
]
OMAR = [{"first_name": "Omar", "last_name": "Rossi", "dob": "1970-06-06"}]
KEYBOARD = {"switch type": "clicky", "backlight": "none", "size": "full size"}
KEYBOARDS = [
    KEYBOARD,
    {"switch type": "tactile", "backlight": "white", "size": "80%"},
    {"switch type": "clicky", "backlight": "RGB", "size": "full size"},
]
ORDER = [
    {"item_id": "1111111111", "name": "T-Shirt", "options": {"color": "blue", "size": "S"}},
    {"item_id": "2222222222", "name": "T-Shirt", "options": {"color": "red", "size": "S"}},
    {"item_id": "3333333333", "name": "Headphones", "options": {"color": "black"}},
]


@pytest.mark.parametrize(
    ("text", "actual", "expected"),
    [
        ("$1,000.00", 1000, True),
        ("1000 dollars", 1000.0, True),
        ("three", 3, True),
        ("3 checked bags", 3, True),
        ("$99.99", 100, False),
        ("a few", 3, None),
        ("2 or 3", 3, None),
    ],
)
def test_money_and_numbers(text, actual, expected):
    assert values.same_number(text, actual) is expected


@pytest.mark.parametrize(
    "text",
    ["2024-05-25", "May 25", "May 25th, 2024", "25 May 2024", "5/25/2024", "the 25th of May"],
)
def test_date_formats_mean_the_same_day(text):
    assert [values.same_day(day, "2024-05-25") for day in values.dates(text)] == [True]


def test_another_year_or_day_is_another_date():
    assert not any(values.same_day(day, "2024-05-25") for day in values.dates("May 25, 2023"))
    assert not any(values.same_day(day, "2024-05-25") for day in values.dates("May 26"))


@pytest.mark.parametrize(
    ("text", "actual", "expected"),
    [
        ("economy class", "economy", True),
        ("Basic Economy", "economy", False),  # the longer name wins
        ("basic economy", "basic_economy", True),
        ("first class", "business", None),
    ],
)
def test_cabin(text, actual, expected):
    assert values.same_choice(text, actual, CONFIG.params["cabin"].choices) is expected


@pytest.mark.parametrize(
    ("text", "actual", "expected"),
    [
        ("New York", "EWR", True),
        ("New York (JFK)", "EWR", False),  # a code is exact
        ("Chicago", "ORD", True),
        ("Boston", "ORD", False),
        ("Paris", "ORD", None),
    ],
)
def test_airports(text, actual, expected):
    assert values.same_place(text, actual, CONFIG.params["origin"].names) is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("HAT056 on May 25", True),
        ("HAT056", True),
        ("May 26, 2024", True),
        ("HAT056 on May 26", False),  # that is the date of the other flight
        ("HAT999", False),
        ("the second option", None),
    ],
)
def test_flights(text, expected):
    assert values.same_dated_code(text, FLIGHTS, CONFIG.params["flights"]) is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Omar Rossi (DOB: 1970-06-06)", True),
        ("omar rossi", True),
        ("Omar Rossi, June 7, 1970", False),
        ("Ivan Garcia", False),
        ("my brother", None),
    ],
)
def test_passengers(text, expected):
    assert values.same_person(text, OMAR, CUSTOMER) is expected


def test_myself_is_the_owner_of_the_booking():
    mia = [{"first_name": "Mia", "last_name": "Li", "dob": "1990-04-05"}]
    assert values.same_person("myself", mia, CUSTOMER) is True
    assert values.same_person("myself", OMAR, CUSTOMER) is False


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("921 Park Avenue, Suite 892, Chicago, IL 60612", True),
        ("921 Park Avenue, Apt 892, Chicago, Illinois 60612, USA", True),
        ("my Chicago address", True),
        ("912 Park Avenue, Chicago", False),
        ("my new address", None),
        ("my Denver address", None),
    ],
)
def test_addresses(text, expected):
    assert values.same_address(text, ADDRESS) is expected


@pytest.mark.parametrize(
    ("text", "used", "expected"),
    [
        ("gift card", "gift_card_7091239", True),
        ("gift card", "credit_card_4421486", False),
        ("Visa ending in 7447", "credit_card_4421486", True),
        ("Visa ending in 7447", "credit_card_9513926", False),
        ("Mastercard", "credit_card_9513926", True),
        ("my visa credit card", "credit_card_9513926", False),
        ("credit card ending in 9513", "credit_card_9513926", True),  # digits of the id
        ("card ending in 0000", "credit_card_9513926", None),  # no such card on file
        ("gift_card_7091239", "gift_card_7091239", True),
        ("gift_card_7091239", "gift_card_1", False),
        ("7091239", "gift_card_7091239", True),  # an id without its kind
        ("7091239", "credit_card_4421486", False),
        ("1234567", "gift_card_7091239", None),
        ("gift card with $1500 on it", "gift_card_7091239", True),
        ("the usual one", "gift_card_7091239", None),
        ("original payment method", "gift_card_7091239", True),
        ("original payment method", "credit_card_4421486", False),
    ],
)
def test_payment_methods(text, used, expected):
    original = "gift_card_7091239"
    assert values.same_payment(text, used, CUSTOMER, original, CONFIG.payments) is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("clicky switches, full size", True),
        ("clicky, no backlight", True),
        ("clicky with RGB backlight", False),
        ("a nicer keyboard", None),
        ("clicky or tactile", None),
    ],
)
def test_item_descriptions(text, expected):
    assert values.fits_options(text, KEYBOARD, KEYBOARDS, CONFIG.items) is expected


def test_the_s_in_a_short_form_is_not_size_s():
    sizes = [{"size": "S"}, {"size": "M"}]
    assert values.fits_options("it's nice", {"size": "M"}, sizes, CONFIG.items) is None
    assert values.fits_options("medium", {"size": "M"}, sizes, CONFIG.items) is True


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2222222222", ["2222222222"]),
        ("the red t-shirt", ["2222222222"]),
        ("a T-Shirt", ["1111111111", "2222222222"]),
        ("headphone", ["3333333333"]),
        ("everything", ["1111111111", "2222222222", "3333333333"]),
        ("sofa", []),
    ],
)
def test_items_in_an_order(text, expected):
    found = values.described_items(text, ORDER, CONFIG.items)
    assert [item["item_id"] for item in found] == expected
