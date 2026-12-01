import pytest

from convert import safe_int


@pytest.mark.parametrize("value, expected", [("12", 12), (" 7 ", 7), (5, 5), ("abc", 0), ("3.7", 0)])
def test_values(value: object, expected: int) -> None:
    assert safe_int(value) == expected


def test_none_gives_default() -> None:
    assert safe_int(None) == 0
    assert safe_int(None, default=-1) == -1


def test_list_gives_default() -> None:
    assert safe_int([1]) == 0
