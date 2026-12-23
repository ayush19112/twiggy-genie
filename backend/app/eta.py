from math import asin, ceil, cos, radians, sin, sqrt

EARTH_RADIUS_KM = 6371
MINUTES_PER_KM = 3  # 20 km/h is 3 minutes per km


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Straight-line (haversine) distance."""
    dlat = radians(lat2 - lat1)
    dlng = radians(lng2 - lng1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlng / 2) ** 2
    return 2 * EARTH_RADIUS_KM * asin(sqrt(a))


def eta_minutes(prep_minutes: list[int], km: float) -> int:
    """Slowest dish plus travel time, rounded up."""
    if not prep_minutes:
        raise ValueError("no dishes")
    return ceil(max(prep_minutes) + km * MINUTES_PER_KM)
