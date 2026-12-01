def split_bill(total_cents: int, people: int) -> list[int]:
    """Split total_cents between people as evenly as possible. Shares are whole cents,
    the first people pay the extra cents, and the shares always add up to the total."""
    if people < 1:
        raise ValueError("need at least one person")
    share, extra = divmod(total_cents, people)
    return [share + 1 if i < extra else share for i in range(people)]
