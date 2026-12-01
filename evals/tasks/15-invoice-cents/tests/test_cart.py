from shop.cart import cart_total_cents


def test_cart_total() -> None:
    assert cart_total_cents([1.10, 2.20]) == 330


def test_empty_cart() -> None:
    assert cart_total_cents([]) == 0
