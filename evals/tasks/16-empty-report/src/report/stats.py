def mean(values: list[float]) -> float | None:
    """Average of values, or None when there are no values. Callers must handle None."""
    if not values:
        return None
    return sum(values) / len(values)
