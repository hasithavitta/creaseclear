"""Geospatial and timestamp utility functions."""

from datetime import datetime, timezone
import math
from typing import Optional

EARTH_RADIUS_KM = 6371.0


def is_valid_number(value: object) -> bool:
    """Return True if value is a finite int or float (excluding booleans)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(value)


def is_valid_coordinates(
    latitude: Optional[float],
    longitude: Optional[float],
) -> bool:
    """Validate geographic coordinates within WGS84 bounds."""
    if not (is_valid_number(latitude) and is_valid_number(longitude)):
        return False
    assert latitude is not None and longitude is not None
    return -90.0 <= float(latitude) <= 90.0 and -180.0 <= float(longitude) <= 180.0


def haversine_km(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
) -> float:
    """Compute great-circle distance between two coordinates in kilometres."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return EARTH_RADIUS_KM * c


def parse_utc_timestamp(timestamp: Optional[str]) -> Optional[datetime]:
    """Parse an ISO-8601 timestamp string into a timezone-aware UTC datetime."""
    if not timestamp or not isinstance(timestamp, str):
        return None
    normalized = timestamp.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_age_hours(
    observed_at: Optional[str],
    reference_time: datetime,
) -> Optional[float]:
    """Compute observation age in hours relative to reference_time.

    Returns None for unparseable timestamps or future observations.
    """
    observed_dt = parse_utc_timestamp(observed_at)
    if observed_dt is None:
        return None
    ref_utc = (
        reference_time.replace(tzinfo=timezone.utc)
        if reference_time.tzinfo is None
        else reference_time.astimezone(timezone.utc)
    )
    delta_seconds = (ref_utc - observed_dt).total_seconds()
    if delta_seconds < 0:
        return None
    return delta_seconds / 3600.0
