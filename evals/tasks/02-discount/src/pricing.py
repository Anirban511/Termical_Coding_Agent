def apply_discount(price: float, percent: float) -> float:
    """Price after taking `percent` off, rounded to cents. percent must be 0 to 100."""
    if not 0 <= percent <= 100:
        raise ValueError("percent must be between 0 and 100")
    return round(price * (1 + percent / 100), 2)
