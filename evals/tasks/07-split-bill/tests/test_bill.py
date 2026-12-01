import pytest

from bill import split_bill


def test_even_split() -> None:
    assert split_bill(1000, 4) == [250, 250, 250, 250]


def test_extra_cents_go_to_the_first_people() -> None:
    assert split_bill(1000, 3) == [334, 333, 333]


def test_shares_add_up() -> None:
    assert sum(split_bill(101, 7)) == 101


def test_one_person() -> None:
    assert split_bill(5, 1) == [5]


def test_nobody() -> None:
    with pytest.raises(ValueError):
        split_bill(100, 0)
