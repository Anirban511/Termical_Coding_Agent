def is_leap(year: int) -> bool:
    """Gregorian leap year: divisible by 4, except centuries, except every 400 years."""
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def days_in_february(year: int) -> int:
    return 29 if is_leap(year) else 28
