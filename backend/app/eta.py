from math import asin, ceil, cos, radians, sin, sqrt

EARTH_RADIUS_KM = 6371
SPEED_KMH = 20  # assumed delivery speed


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
    # Multiply before dividing so whole results stay whole (7 km is 21, not 21.000000000000004).
    return ceil(max(prep_minutes) + km * 60 / SPEED_KMH)
