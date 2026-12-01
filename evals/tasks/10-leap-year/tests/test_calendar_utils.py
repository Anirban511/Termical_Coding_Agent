import pytest

from calendar_utils import days_in_february, is_leap


@pytest.mark.parametrize(
    "year, leap", [(2024, True), (2023, False), (1900, False), (2000, True), (2100, False), (2400, True)]
)
def test_is_leap(year: int, leap: bool) -> None:
    assert is_leap(year) is leap


def test_february_2000() -> None:
    assert days_in_february(2000) == 29
