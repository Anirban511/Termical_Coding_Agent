from tags import add_tag


def test_each_call_without_a_list_starts_fresh() -> None:
    assert add_tag("a") == ["a"]
    assert add_tag("b") == ["b"]


def test_adds_to_a_given_list() -> None:
    assert add_tag("new", ["old"]) == ["old", "new"]


def test_no_duplicates() -> None:
    assert add_tag("x", ["x"]) == ["x"]
