from nesting import flatten


def test_deep() -> None:
    assert flatten([1, [2, [3, [4]]]]) == [1, 2, 3, 4]


def test_tuples() -> None:
    assert flatten([(1, 2), [3, (4,)]]) == [1, 2, 3, 4]


def test_strings_stay_whole() -> None:
    assert flatten(["ab", ["cd"]]) == ["ab", "cd"]


def test_empty() -> None:
    assert flatten([]) == []
