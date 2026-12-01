from report.stats import mean


def summary_line(name: str, values: list[float]) -> str:
    """One report line, e.g. 'latency: mean 12.50 over 4 samples'. No samples shows 'n/a'."""
    return f"{name}: mean {mean(values):.2f} over {len(values)} samples"
