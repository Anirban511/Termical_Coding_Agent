from shop.money import format_cents


def test_format_cents() -> None:
    assert format_cents(5) == "$0.05"
    assert format_cents(1999) == "$19.99"
