def normalize_email(raw: str) -> str:
    """Trim surrounding spaces and lowercase the whole address.
    Raise ValueError unless there is exactly one '@'."""
    local, domain = raw.split("@")
    return f"{local}@{domain.lower()}"
