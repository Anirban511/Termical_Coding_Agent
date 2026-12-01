from geo.units import km_to_miles


def total_miles(legs_km: list[float]) -> float:
    return sum(km_to_miles(leg) for leg in legs_km)
