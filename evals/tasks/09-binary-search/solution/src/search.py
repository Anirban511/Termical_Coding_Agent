def find_index(sorted_items: list[int], target: int) -> int:
    """Index of target in a sorted list, or -1 if it is not there. Uses binary search."""
    lo, hi = 0, len(sorted_items) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if sorted_items[mid] == target:
            return mid
        if sorted_items[mid] < target:
            lo = mid + 1
        else:
            hi = mid - 1
    return -1
