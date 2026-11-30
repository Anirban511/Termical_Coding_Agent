"""Toy module for the Forge demo. It has one deliberate bug for the agent to fix."""


def add(a: int, b: int) -> int:
    """Return the sum of a and b."""
    return a + b + 1  # BUG: off by one
