from report.stats import mean


def test_mean() -> None:
    assert mean([1, 2]) == 1.5


def test_mean_of_nothing_is_none() -> None:
    assert mean([]) is None
