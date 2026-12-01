def normalize_email(raw: str) -> str:
    """Trim surrounding spaces and lowercase the whole address.
    Raise ValueError unless there is exactly one '@'."""
    cleaned = raw.strip().lower()
    if cleaned.count("@") != 1:
        raise ValueError(f"not a valid email: {raw!r}")
    return cleaned
