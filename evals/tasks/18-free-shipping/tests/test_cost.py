from shipping.cost import shipping_cost


def test_exactly_the_minimum_ships_free() -> None:
    assert shipping_cost(50.00) == 0.0


def test_just_below_pays() -> None:
    assert shipping_cost(49.99) == 4.99


def test_above_ships_free() -> None:
    assert shipping_cost(80.00) == 0.0
