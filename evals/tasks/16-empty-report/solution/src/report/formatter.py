from report.stats import mean


def summary_line(name: str, values: list[float]) -> str:
    """One report line, e.g. 'latency: mean 12.50 over 4 samples'. No samples shows 'n/a'."""
    m = mean(values)
    shown = "n/a" if m is None else f"{m:.2f}"
    return f"{name}: mean {shown} over {len(values)} samples"
