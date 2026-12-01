from collections.abc import Callable

from notify.config import DEFAULTS


def send(message: str, transport: Callable[[str], bool], retries: int | None = None) -> int:
    """Send with `transport`, retrying after each failure. retries=None uses the configured
    default; retries=0 means one attempt only. Returns the number of attempts made."""
    limit = DEFAULTS["retries"] if retries is None else retries
    attempts = 0
    while True:
        attempts += 1
        if transport(message) or attempts > limit:
            return attempts
