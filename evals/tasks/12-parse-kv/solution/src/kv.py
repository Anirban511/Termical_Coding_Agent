def parse_kv(text: str) -> dict[str, str]:
    """Parse 'key=value' pairs separated by ';'. Spaces around keys and values are ignored,
    empty parts are skipped, and a value may itself contain '='."""
    result = {}
    for part in text.split(";"):
        if not part.strip():
            continue
        key, value = part.split("=", 1)
        result[key.strip()] = value.strip()
    return result
