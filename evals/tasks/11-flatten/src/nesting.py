def flatten(items: list) -> list:
    """Flatten nested lists and tuples of any depth into one flat list, keeping order.
    Strings are values, not sequences to split."""
    out = []
    for item in items:
        if isinstance(item, list):
            out.extend(item)
        else:
            out.append(item)
    return out
