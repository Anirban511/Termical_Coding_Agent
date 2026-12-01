import pytest

from batching import chunks


def test_last_chunk_shorter() -> None:
    assert chunks(list(range(7)), 3) == [[0, 1, 2], [3, 4, 5], [6]]


def test_exact_fit() -> None:
    assert chunks(list(range(6)), 3) == [[0, 1, 2], [3, 4, 5]]


def test_size_bigger_than_list() -> None:
    assert chunks([1, 2, 3], 10) == [[1, 2, 3]]


def test_empty() -> None:
    assert chunks([], 3) == []


def test_bad_size() -> None:
    with pytest.raises(ValueError):
        chunks([1], 0)
