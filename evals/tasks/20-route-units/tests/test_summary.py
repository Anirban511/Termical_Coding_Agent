from geo.summary import route_summary


def test_two_legs() -> None:
    assert route_summary([2.0, 3.0]) == "Total: 3.1 mi over 2 legs"


def test_ten_miles() -> None:
    assert route_summary([16.09344]) == "Total: 10.0 mi over 1 legs"


def test_no_legs() -> None:
    assert route_summary([]) == "Total: 0.0 mi over 0 legs"
