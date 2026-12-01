import pytest

from search import find_index

ITEMS = [1, 3, 5, 7, 9]


@pytest.mark.parametrize("index", range(len(ITEMS)))
def test_finds_every_item(index: int) -> None:
    assert find_index(ITEMS, ITEMS[index]) == index


def test_missing() -> None:
    assert find_index(ITEMS, 4) == -1


def test_empty() -> None:
    assert find_index([], 1) == -1


def test_single_item() -> None:
    assert find_index([4], 4) == 0
