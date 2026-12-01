from report.formatter import summary_line


def test_summary_line() -> None:
    assert summary_line("latency", [10, 15]) == "latency: mean 12.50 over 2 samples"


def test_no_samples() -> None:
    assert summary_line("latency", []) == "latency: mean n/a over 0 samples"
