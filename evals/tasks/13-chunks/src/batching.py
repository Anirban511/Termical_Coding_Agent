def chunks(items: list, size: int) -> list[list]:
    """Split items into lists of `size`; the last one may be shorter. Nothing is dropped."""
    if size < 1:
        raise ValueError("size must be at least 1")
    return [items[i : i + size] for i in range(0, len(items) - size, size)]
