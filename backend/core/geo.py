"""Straight-line distance helpers. Estimates only, never live traffic."""

from math import asin, cos, radians, sin, sqrt

EARTH_RADIUS_KM = 6371.0
ROAD_FACTOR = 1.3  # straight line x 1.3 as a rough road estimate


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in kilometres."""
    p1, p2 = radians(lat1), radians(lat2)
    dlat = p2 - p1
    dlon = radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(p1) * cos(p2) * sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_KM * asin(min(1.0, sqrt(a)))


def trip_km(
    origin: tuple[float, float],
    point: tuple[float, float],
    shelter: tuple[float, float],
) -> float:
    """Estimated leg: origin -> point -> shelter, times the road factor."""
    return ROAD_FACTOR * (
        haversine_km(*origin, *point) + haversine_km(*point, *shelter)
    )
