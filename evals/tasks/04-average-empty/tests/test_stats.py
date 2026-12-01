from stats import average


def test_simple() -> None:
    assert average([1, 2, 3]) == 2.0


def test_empty_is_zero() -> None:
    assert average([]) == 0.0


def test_negatives_cancel() -> None:
    assert average([-1, 1]) == 0.0


def test_single() -> None:
    assert average([2.5]) == 2.5
