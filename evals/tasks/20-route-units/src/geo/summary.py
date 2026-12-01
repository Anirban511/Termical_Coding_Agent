from geo.route import total_miles


def route_summary(legs_km: list[float]) -> str:
    """For example 'Total: 3.1 mi over 2 legs'."""
    return f"Total: {total_miles(legs_km):.1f} mi over {len(legs_km)} legs"
