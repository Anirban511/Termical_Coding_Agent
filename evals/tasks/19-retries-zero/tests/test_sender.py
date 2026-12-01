from notify.sender import send


def always_fail(message: str) -> bool:
    return False


def test_zero_retries_means_one_attempt() -> None:
    assert send("hi", always_fail, retries=0) == 1


def test_two_retries() -> None:
    assert send("hi", always_fail, retries=2) == 3


def test_default_retries() -> None:
    assert send("hi", always_fail) == 4


def test_success_stops_retrying() -> None:
    results = iter([False, True])
    assert send("hi", lambda m: next(results), retries=5) == 2
