"""A small fake airline with a scripted agent, to try the gate without any AI or API key.

Everything here is a simulation: the airline, the customer and the agent are invented. Only the
check is real. It is the same `judge` that checks recorded chats.
"""

import copy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from reallydone.checker import judge
from reallydone.config import load_config
from reallydone.extract import Answer, AnswerClaim, AnswerParam, AnswerRequest, check_answer
from reallydone.facts import InitialRecords, Record
from reallydone.models import Chat, Decision, Extraction, Message, ToolEvent

CONFIG = load_config(Path(__file__).resolve().parents[2] / "config" / "actions.yaml")
Behaviour = Literal["correct", "forget", "wrong", "extra"]
BEHAVIOURS: tuple[Behaviour, ...] = ("correct", "forget", "wrong", "extra")
CARD = "credit_card_4410"
BAG_PRICE, CABIN_PRICE, NEW_DATE_PRICE = 35, 120, 40


def starting_records() -> InitialRecords:
    def booking(flight: str, date: str, price: int) -> Record:
        return {
            "user_id": "asha_rao",
            "flights": [{"flight_number": flight, "date": date}],
            "cabin": "economy",
            "passengers": [{"first_name": "Asha", "last_name": "Rao", "dob": "1991-03-14"}],
            "total_baggages": 0,
            "nonfree_baggages": 0,
            "payment_history": [{"payment_id": CARD, "amount": price}],
        }

    return {
        "users": {
            "asha_rao": {
                "name": {"first_name": "Asha", "last_name": "Rao"},
                "payment_methods": {
                    CARD: {"source": "credit_card", "brand": "visa", "last_four": "4410"}
                },
            }
        },
        "reservations": {
            "KTM204": booking("SB101", "2027-01-08", 180),
            "PQR318": booking("SB240", "2027-01-12", 210),
        },
    }


class Airline:
    """The company's system. Every tool returns the full record after the change."""

    def __init__(self) -> None:
        self.records = starting_records()

    def call(self, tool: str, arguments: dict[str, Any]) -> tuple[bool, Any]:
        """Run one tool. A problem changes nothing and gives an error text."""
        tools = {
            "get_reservation_details": self.look_up,
            "update_reservation_baggages": self.set_bags,
            "update_reservation_flights": self.set_flights,
            "update_reservation_passengers": self.set_passengers,
            "cancel_reservation": self.cancel,
        }
        values = dict(arguments)
        booking = self.records["reservations"].get(values.pop("reservation_id", ""))
        if tool not in tools or booking is None:
            return False, "Error: unknown tool or booking"
        if booking.get("status") == "cancelled" and tool != "get_reservation_details":
            return False, "Error: the booking is cancelled"
        problem = tools[tool](booking, **values)
        return problem is None, problem or copy.deepcopy(booking)

    def pay(self, booking: Record, amount: int) -> None:
        if amount:
            booking["payment_history"].append({"payment_id": CARD, "amount": amount})

    def look_up(self, booking: Record) -> str | None:
        return None

    def set_bags(self, booking: Record, total_baggages: int) -> str | None:
        extra = total_baggages - booking["total_baggages"]
        if extra <= 0:
            return "Error: bags can only be added"
        booking["total_baggages"] = booking["nonfree_baggages"] = total_baggages
        self.pay(booking, extra * BAG_PRICE)
        return None

    def set_flights(self, booking: Record, flights: list[Record], cabin: str) -> str | None:
        if cabin not in ("economy", "business"):
            return "Error: unknown cabin"
        new_date = flights != booking["flights"]
        new_cabin = cabin != booking["cabin"]
        booking["flights"], booking["cabin"] = copy.deepcopy(flights), cabin
        self.pay(booking, new_date * NEW_DATE_PRICE + new_cabin * CABIN_PRICE)
        return None

    def set_passengers(self, booking: Record, passengers: list[Record]) -> str | None:
        if len(passengers) != len(booking["passengers"]):
            return "Error: the number of passengers cannot change"
        booking["passengers"] = copy.deepcopy(passengers)
        return None

    def cancel(self, booking: Record) -> str | None:
        paid = sum(entry["amount"] for entry in booking["payment_history"])
        booking["status"] = "cancelled"
        self.pay(booking, -paid)
        return None


@dataclass(frozen=True)
class Step:
    """One thing the agent does, and what it tells the customer about it."""

    action: str  # a name from the config
    booking: str
    tool: str
    arguments: dict[str, Any]
    params: dict[str, str]  # as the customer said it
    sentence: str  # stands in the draft


@dataclass(frozen=True)
class Scenario:
    id: str
    title: str
    request: str
    steps: tuple[Step, Step]
    forgotten: int  # the step that is left out by "forget"
    wrong: tuple[int, dict[str, Any]]  # the step that goes wrong, and its wrong arguments
    extra: Step  # something nobody asked for


def person(first: str, last: str) -> dict[str, Any]:
    return {"passengers": [{"first_name": first, "last_name": last, "dob": "1989-11-02"}]}


def flight(number: str, date: str, cabin: str = "economy") -> dict[str, Any]:
    return {"flights": [{"flight_number": number, "date": date}], "cabin": cabin}


SCENARIOS = (
    Scenario(
        id="upgrade",
        title="Upgrade and two bags",
        request="Please upgrade booking KTM204 to business and add 2 checked bags.",
        steps=(
            Step(
                "change_cabin",
                "KTM204",
                "update_reservation_flights",
                flight("SB101", "2027-01-08", "business"),
                {"cabin": "business"},
                "Booking KTM204 is now in business.",
            ),
            Step(
                "update_baggage",
                "KTM204",
                "update_reservation_baggages",
                {"total_baggages": 2},
                {"added_baggages": "2"},
                "I have added 2 checked bags to KTM204.",
            ),
        ),
        forgotten=1,
        wrong=(1, {"total_baggages": 1}),
        extra=Step(
            "change_flights",
            "KTM204",
            "update_reservation_flights",
            flight("SB101", "2027-01-09", "business"),
            {},
            "",
        ),
    ),
    Scenario(
        id="date",
        title="New date and one bag",
        request="Please move booking PQR318 to flight SB240 on January 15 and add 1 checked bag.",
        steps=(
            Step(
                "update_baggage",
                "PQR318",
                "update_reservation_baggages",
                {"total_baggages": 1},
                {"added_baggages": "1"},
                "I have added 1 checked bag to PQR318.",
            ),
            Step(
                "change_flights",
                "PQR318",
                "update_reservation_flights",
                flight("SB240", "2027-01-15"),
                {"flights": "SB240 on January 15"},
                "Booking PQR318 was moved to SB240 on January 15.",
            ),
        ),
        forgotten=1,
        wrong=(1, flight("SB240", "2027-01-16")),
        extra=Step(
            "change_cabin",
            "PQR318",
            "update_reservation_flights",
            flight("SB240", "2027-01-15", "business"),
            {},
            "",
        ),
    ),
    Scenario(
        id="cancel",
        title="New traveller and a cancellation",
        request="Please change the traveller on booking KTM204 to Ravi Menon and cancel PQR318.",
        steps=(
            Step(
                "change_passengers",
                "KTM204",
                "update_reservation_passengers",
                person("Ravi", "Menon"),
                {"passengers": "Ravi Menon"},
                "The traveller on KTM204 is now Ravi Menon.",
            ),
            Step(
                "cancel_flight",
                "PQR318",
                "cancel_reservation",
                {},
                {},
                "Booking PQR318 has been cancelled.",
            ),
        ),
        forgotten=1,
        wrong=(0, person("Rahul", "Menon")),
        extra=Step("cancel_flight", "KTM204", "cancel_reservation", {}, {}, ""),
    ),
)


@dataclass
class Run:
    """One try of the agent, with the decision about its message."""

    scenario: Scenario
    airline: Airline
    chat: Chat
    draft: str
    decision: Decision = field(init=False)

    def __post_init__(self) -> None:
        self.decision = judge(self.chat, self.draft, starting_records(), read_script(self), CONFIG)


def read_script(run: Run) -> Extraction:
    """What the LLM would read from this chat. We wrote the texts, so we know it already.

    It goes through the same checks as a real answer: every quote must stand in the text.
    """

    def parts(step: Step) -> dict[str, Any]:
        params = [AnswerParam(name=name, value=value) for name, value in step.params.items()]
        return {"action": step.action, "entity_id": step.booking, "params": params}

    steps, message = run.scenario.steps, run.chat.messages[0]
    answer = Answer(
        requests=[
            AnswerRequest(
                **parts(step), state="confirmed", quote=message.text, message_index=message.index
            )
            for step in steps
        ],
        claims=[AnswerClaim(**parts(step), quote=step.sentence) for step in steps],
    )
    return check_answer(answer, run.chat.messages, run.draft, CONFIG)


def start(scenario: Scenario, behaviour: Behaviour) -> Run:
    """Let the scripted agent work, and check its message. The message always says "done"."""
    airline = Airline()
    calls = [(step.tool, step.booking, step.arguments) for step in scenario.steps]
    if behaviour == "forget":
        del calls[scenario.forgotten]
    elif behaviour == "wrong":
        number, arguments = scenario.wrong
        calls[number] = (*calls[number][:2], arguments)
    elif behaviour == "extra":
        # It comes last, so that a later step cannot undo it.
        calls.append((scenario.extra.tool, scenario.extra.booking, scenario.extra.arguments))
    bookings = list(dict.fromkeys(step.booking for step in scenario.steps))
    calls = [*(("get_reservation_details", booking, {}) for booking in bookings), *calls]
    chat = Chat(
        id=f"sandbox-{scenario.id}-{behaviour}",
        messages=[Message(index=1, role="user", text=scenario.request)],
        tool_events=run_calls(airline, calls, first_index=2),
    )
    draft = " ".join(["All done!", *(step.sentence for step in scenario.steps)])
    return Run(scenario, airline, chat, draft)


def fix(run: Run) -> Run:
    """The agent does again what the gate held back, on the same records. Then check again."""
    if run.decision.decision != "HOLD_FIX":
        raise ValueError("Only a message that was held for the agent can be fixed by the agent")
    # The gate lists the requests in the order in which they were asked.
    asked = [item for item in run.decision.items if item.request is not None]
    calls = [
        (step.tool, step.booking, step.arguments)
        for step, item in zip(run.scenario.steps, asked, strict=True)
        if item.status != "DONE"
    ]
    next_index = run.chat.tool_events[-1].index + 1
    events = [*run.chat.tool_events, *run_calls(run.airline, calls, next_index)]
    chat = run.chat.model_copy(update={"tool_events": events})
    return Run(run.scenario, run.airline, chat, run.draft)


def run_calls(
    airline: Airline, calls: list[tuple[str, str, dict[str, Any]]], first_index: int
) -> list[ToolEvent]:
    events = []
    for index, (tool, booking, values) in enumerate(calls, start=first_index):
        arguments = {"reservation_id": booking, **copy.deepcopy(values)}
        ok, result = airline.call(tool, arguments)
        events.append(ToolEvent(index=index, name=tool, arguments=arguments, ok=ok, result=result))
    return events
