def safe_int(value: object, default: int = 0) -> int:
    """Turn value into an int. Strings may have spaces around them. Anything that cannot be
    converted (None, 'abc', '3.7', a list, ...) gives `default` instead of an error."""
    try:
        return int(value)
    except (ValueError, TypeError):
        return default
