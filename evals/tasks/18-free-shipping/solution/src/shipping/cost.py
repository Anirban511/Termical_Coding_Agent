from shipping.rules import FLAT_RATE, FREE_SHIPPING_MIN


def shipping_cost(order_total: float) -> float:
    """Orders of FREE_SHIPPING_MIN or more ship free; all others pay FLAT_RATE."""
    return 0.0 if order_total >= FREE_SHIPPING_MIN else FLAT_RATE
