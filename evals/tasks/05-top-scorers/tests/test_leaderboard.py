from leaderboard import top_scorers

PLAYERS = [
    {"name": "dan", "score": 30},
    {"name": "ann", "score": 10},
    {"name": "bob", "score": 30},
    {"name": "cat", "score": 20},
]


def test_top_two_with_tie_broken_by_name() -> None:
    assert top_scorers(PLAYERS, 2) == ["bob", "dan"]


def test_top_three() -> None:
    assert top_scorers(PLAYERS, 3) == ["bob", "dan", "cat"]


def test_k_larger_than_list() -> None:
    assert top_scorers(PLAYERS, 10) == ["bob", "dan", "cat", "ann"]


def test_k_zero() -> None:
    assert top_scorers(PLAYERS, 0) == []
