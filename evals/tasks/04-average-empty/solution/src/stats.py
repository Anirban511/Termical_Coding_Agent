def average(numbers: list[float]) -> float:
    """Mean of `numbers`. An empty list averages to 0.0."""
    if not numbers:
        return 0.0
    return sum(numbers) / len(numbers)
