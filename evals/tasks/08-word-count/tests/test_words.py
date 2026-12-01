from words import word_counts


def test_repeated_word() -> None:
    assert word_counts("the cat and the hat")["the"] == 2


def test_case_and_punctuation() -> None:
    assert word_counts("Hello, hello! HELLO.") == {"hello": 3}


def test_empty() -> None:
    assert word_counts("") == {}


def test_apostrophes() -> None:
    assert word_counts("don't stop") == {"don't": 1, "stop": 1}
