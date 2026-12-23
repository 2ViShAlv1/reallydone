from eval.metrics import Outcome, difference, draws, measure, middle_95, rates


def outcomes(*cases):
    return [Outcome(task, wrong, stop) for task, wrong, stop in cases]


MIXED = outcomes((1, True, True), (1, True, False), (2, False, True), (3, False, False))


def test_rates():
    result = rates(MIXED)
    assert (result["wrong_jobs"], result["stops"]) == (2, 2)
    assert (result["right_stops"], result["false_stops"]) == (1, 1)
    assert result["precision"] == result["recall"] == result["false_stop_share"] == 0.5
    assert result["share_right"] == 0.5


def test_never_stopping_has_no_precision():
    result = measure(outcomes((1, True, False), (2, False, False)))
    assert result["precision"] is None
    assert result["range_95"]["precision"] is None
    assert result["recall"] == 0


def test_whole_tasks_are_drawn_and_never_single_chats():
    for draw in draws(["a", "a", "a", "b"])[:50]:
        assert draw.count(0) == draw.count(1) == draw.count(2)
        assert draw.count(0) + draw.count(3) == 2


def test_the_range_is_repeatable_and_holds_the_result():
    first, again = measure(MIXED), measure(MIXED)
    assert first == again
    low, high = first["range_95"]["share_right"]
    assert low <= first["share_right"] <= high


def test_middle_95():
    assert middle_95([float(i) for i in range(1001)]) == [25.0, 975.0]


def test_difference_compares_the_same_chats():
    perfect = outcomes((1, True, True), (2, False, False))
    never = outcomes((1, True, False), (2, False, False))
    assert difference(perfect, never)["share_right"] == 0.5
    assert difference(perfect, perfect) == {"share_right": 0.0, "range_95": [0.0, 0.0]}
