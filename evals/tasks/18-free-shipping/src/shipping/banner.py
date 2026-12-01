from shipping.rules import FREE_SHIPPING_MIN


def banner() -> str:
    return f"Free shipping on orders of ${FREE_SHIPPING_MIN:.2f} or more"
