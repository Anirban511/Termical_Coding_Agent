"""One test that fails until the bug in calc.add is fixed."""

from calc import add


def test_add() -> None:
    assert add(2, 3) == 5
