"""Spatiotemporal weighting for air-quality station readings."""

from datetime import datetime
import math
from typing import Iterable, Optional

from src.models.scoring import Ground, StationReading, WeightedStation
from src.utils.geo import (
    compute_age_hours,
    haversine_km,
    is_valid_coordinates,
    is_valid_number,
)

DISTANCE_OFFSET_KM = 0.5
DISTANCE_EXPONENT = 1.5
TIME_DECAY_HOURS = 2.0


def compute_raw_weight(distance_km: float, age_hours: float) -> float:
    """Compute spatiotemporal weight:

    w_i = 1 / (d_i + 0.5)^1.5 * exp(-Δt_i / 2.0)
    """
    if not (is_valid_number(distance_km) and is_valid_number(age_hours)):
        raise ValueError("distance_km and age_hours must be finite numbers.")
    if distance_km < 0.0:
        raise ValueError("distance_km cannot be negative.")
    if age_hours < 0.0:
        raise ValueError("age_hours cannot be negative.")

    spatial_term = 1.0 / ((distance_km + DISTANCE_OFFSET_KM) ** DISTANCE_EXPONENT)
    temporal_term = math.exp(-age_hours / TIME_DECAY_HOURS)
    return spatial_term * temporal_term


def weight_stations(
    ground: Ground,
    stations: Iterable[StationReading],
    reference_time: datetime,
) -> tuple[tuple[WeightedStation, ...], Optional[float]]:
    """Filter valid station readings, compute normalized weights, and estimate AQI.

    Invalid readings (missing/out-of-bounds coordinates, non-finite or negative AQI,
    invalid or future timestamps, or underflowed zero weights) are safely skipped.
    """
    if not is_valid_coordinates(ground.latitude, ground.longitude):
        raise ValueError(f"Invalid coordinates for ground '{ground.ground_id}'.")

    candidates: list[tuple[str, float, float, float, float]] = []

    for station in stations:
        if not is_valid_coordinates(station.latitude, station.longitude):
            continue
        if not is_valid_number(station.aqi) or float(station.aqi) < 0.0:  # type: ignore[arg-type]
            continue

        age_hours = compute_age_hours(station.observed_at, reference_time)
        if age_hours is None:
            continue

        assert station.latitude is not None and station.longitude is not None
        distance_km = haversine_km(
            ground.latitude,
            ground.longitude,
            float(station.latitude),
            float(station.longitude),
        )
        raw_weight = compute_raw_weight(distance_km, age_hours)
        if raw_weight <= 0.0 or not math.isfinite(raw_weight):
            continue

        candidates.append(
            (
                station.station_id,
                distance_km,
                age_hours,
                float(station.aqi),  # type: ignore[arg-type]
                raw_weight,
            )
        )

    if not candidates:
        return (), None

    total_weight = sum(item[4] for item in candidates)
    if total_weight <= 0.0 or not math.isfinite(total_weight):
        return (), None

    weighted: list[WeightedStation] = []
    estimated_aqi = 0.0

    for station_id, distance_km, age_hours, aqi, raw_weight in candidates:
        normalized_weight = raw_weight / total_weight
        estimated_aqi += normalized_weight * aqi
        weighted.append(
            WeightedStation(
                station_id=station_id,
                distance_km=distance_km,
                age_hours=age_hours,
                aqi=aqi,
                raw_weight=raw_weight,
                normalized_weight=normalized_weight,
            )
        )

    weighted.sort(key=lambda item: (-item.normalized_weight, item.station_id))
    return tuple(weighted), estimated_aqi
