from shipping.banner import banner


def test_banner_promise() -> None:
    assert banner() == "Free shipping on orders of $50.00 or more"
