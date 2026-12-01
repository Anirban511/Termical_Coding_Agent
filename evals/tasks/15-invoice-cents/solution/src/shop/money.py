def to_cents(amount: float) -> int:
    """Dollars as a float (e.g. 19.99) to whole cents (1999)."""
    return round(amount * 100)


def format_cents(cents: int) -> str:
    return f"${cents // 100}.{cents % 100:02d}"
