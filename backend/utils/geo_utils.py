"""
Geospatial calculations and boundary validation utilities for emergency broadcasting.
"""
import math
from typing import Tuple, Optional


def calculate_haversine_distance_km(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float
) -> float:
    """
    Calculate the great-circle distance between two points on the Earth
    in kilometers using the Haversine formula.
    """
    r_earth = 6371.0  # Earth radius in kilometers

    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(delta_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * (math.sin(delta_lambda / 2.0) ** 2)
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return round(r_earth * c, 3)


def is_within_radius(
    center_lat: float,
    center_lon: float,
    point_lat: float,
    point_lon: float,
    radius_km: float
) -> bool:
    """Check if point is within radius_km of center."""
    distance = calculate_haversine_distance_km(center_lat, center_lon, point_lat, point_lon)
    return distance <= radius_km


def get_bounding_box(
    lat: float,
    lon: float,
    radius_km: float
) -> Tuple[float, float, float, float]:
    """
    Calculate bounding box (min_lat, max_lat, min_lon, max_lon)
    for fast SQL indexed range queries before exact Haversine calculation.
    """
    lat_delta = radius_km / 111.0  # ~111 km per degree latitude
    cos_lat = math.cos(math.radians(lat))
    lon_delta = radius_km / (111.0 * max(cos_lat, 0.01))

    return (
        round(lat - lat_delta, 6),
        round(lat + lat_delta, 6),
        round(lon - lon_delta, 6),
        round(lon + lon_delta, 6),
    )


def is_valid_coordinates(lat: Optional[float], lon: Optional[float]) -> bool:
    """Validate latitude (-90 to 90) and longitude (-180 to 180)."""
    if lat is None or lon is None:
        return False
    try:
        f_lat = float(lat)
        f_lon = float(lon)
        return -90.0 <= f_lat <= 90.0 and -180.0 <= f_lon <= 180.0
    except (ValueError, TypeError):
        return False
