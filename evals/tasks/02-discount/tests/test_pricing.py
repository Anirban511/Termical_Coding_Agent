import pytest

from pricing import apply_discount


def test_twenty_percent_off() -> None:
    assert apply_discount(100.0, 20) == 80.0


def test_no_discount() -> None:
    assert apply_discount(19.99, 0) == 19.99


def test_free() -> None:
    assert apply_discount(50.0, 100) == 0.0


def test_rounds_to_cents() -> None:
    assert apply_discount(9.99, 15) == 8.49


def test_bad_percent() -> None:
    with pytest.raises(ValueError):
        apply_discount(10.0, 120)
