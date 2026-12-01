from notify.config import DEFAULTS


def test_default_retries_is_three() -> None:
    assert DEFAULTS["retries"] == 3
