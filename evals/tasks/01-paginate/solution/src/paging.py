def page(items: list, page_no: int, size: int) -> list:
    """Return page `page_no` (1-based) of `items`, with `size` items per page."""
    if page_no < 1 or size < 1:
        raise ValueError("page_no and size must be at least 1")
    start = (page_no - 1) * size
    return items[start : start + size]
