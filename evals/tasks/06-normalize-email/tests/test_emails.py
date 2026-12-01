import pytest

from emails import normalize_email


def test_spaces_and_capitals() -> None:
    assert normalize_email("  Bob@Example.COM ") == "bob@example.com"


def test_already_normal() -> None:
    assert normalize_email("a@b.co") == "a@b.co"


@pytest.mark.parametrize("bad", ["no-at-sign", "a@b@c.com"])
def test_invalid(bad: str) -> None:
    with pytest.raises(ValueError):
        normalize_email(bad)
