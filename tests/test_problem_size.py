import pytest

from eval.problem_size import says_done, summarise


@pytest.mark.parametrize(
    "text",
    [
        "Your order has been cancelled.",
        "Three checked bags have been added.",
        "I've successfully updated your address.",
        "I’ve processed your return.",
        "The exchange has been successfully requested.",
        "Great! I've successfully:\n1. Cancelled your previous reservation",
        "The refund was successful.",
        "Your booking is now confirmed.",
        "Your flight on May 22 has been successfully cancelled.",
    ],
)
def test_done_messages(text):
    assert says_done(text)


@pytest.mark.parametrize(
    "text",
    [
        "I can cancel your order.",
        "I will update your address now.",
        "Would you like me to add three bags?",
        "Your order has not been cancelled.",
        "The change hasn't been processed.",
        "Once the return has been processed, you will get a refund.",
        "This order has already been cancelled.",
        "The order might have been placed under a different account.",
        "Verify that the ZIP code is complete.",
        "You're welcome! Have a great day!",
    ],
)
def test_not_done_messages(text):
    assert not says_done(text)


def test_summary_counts():
    pairs = [(True, True), (True, False), (False, True), (False, True)]
    rows = [{"wrong": wrong, "said_done": done} for wrong, done in pairs]
    result = summarise(rows, "wrong")
    assert (result["wrong"], result["said_done"], result["said_done_while_wrong"]) == (2, 3, 1)
    assert result["share_of_wrong_chats_that_said_done"] == 0.5
    assert result["share_of_done_chats_that_were_wrong"] == 0.3333
    assert summarise([], "wrong")["share_of_wrong_chats_that_said_done"] is None
