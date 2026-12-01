from kv import parse_kv


def test_simple() -> None:
    assert parse_kv("a=1;b=2") == {"a": "1", "b": "2"}


def test_spaces() -> None:
    assert parse_kv(" a = 1 ; b= 2 ") == {"a": "1", "b": "2"}


def test_value_with_equals() -> None:
    assert parse_kv("url=http://x?q=1;mode=fast") == {"url": "http://x?q=1", "mode": "fast"}


def test_empty_parts() -> None:
    assert parse_kv("a=1;;") == {"a": "1"}
    assert parse_kv("") == {}
