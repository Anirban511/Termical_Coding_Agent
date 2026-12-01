import pytest

from paging import page

ITEMS = list(range(1, 11))


def test_first_page() -> None:
    assert page(ITEMS, 1, 3) == [1, 2, 3]


def test_middle_page() -> None:
    assert page(ITEMS, 2, 3) == [4, 5, 6]


def test_last_partial_page() -> None:
    assert page(ITEMS, 4, 3) == [10]


def test_past_the_end_is_empty() -> None:
    assert page(ITEMS, 5, 3) == []


def test_bad_arguments() -> None:
    with pytest.raises(ValueError):
        page(ITEMS, 0, 3)
