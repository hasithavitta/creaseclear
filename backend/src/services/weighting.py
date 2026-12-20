"""Spatiotemporal weighting for air-quality station readings."""

from datetime import datetime
import math
from typing import Iterable, Optional

from src.models.scoring import (
    EvidenceType,
    Ground,
    StationReading,
    WeightedStation,
)
from src.services.freshness import DEFAULT_MAX_FRESH_AGE_HOURS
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
    max_age_hours: Optional[float] = DEFAULT_MAX_FRESH_AGE_HOURS,
) -> tuple[tuple[WeightedStation, ...], Optional[float]]:
    """Filter valid station readings, compute normalized weights, and estimate AQI.

    Pipeline:
        1. Skip readings with missing/out-of-bounds coordinates, non-finite or
           negative AQI, unparseable timestamps, or future observations.
        2. Keep only the latest valid observation per ``station_id`` so that
           repeated snapshots of the same physical station never contribute
           multiple times. Ties on identical ``observed_at`` are broken
           deterministically by (aqi, latitude, longitude).
        3. Exclude observations older than ``max_age_hours`` (default 3.0,
           matching the freshness guardrail). Pass ``None`` to weight all
           valid observations regardless of age (used for freshness
           evaluation only).
        4. Skip candidates whose spatiotemporal weight underflows to zero.
    """
    if not is_valid_coordinates(ground.latitude, ground.longitude):
        raise ValueError(f"Invalid coordinates for ground '{ground.ground_id}'.")

    if max_age_hours is not None and max_age_hours < 0.0:
        raise ValueError("max_age_hours cannot be negative.")

    # station_id -> (age_hours, aqi, latitude, longitude, distance_km,
    #                 raw_weight, evidence_type)
    latest_by_station: dict[
        str, tuple[float, float, float, float, float, float, EvidenceType]
    ] = {}

    for station in stations:
        if not is_valid_coordinates(station.latitude, station.longitude):
            continue
        if not is_valid_number(station.aqi) or float(station.aqi) < 0.0:  # type: ignore[arg-type]
            continue

        age_hours = compute_age_hours(station.observed_at, reference_time)
        if age_hours is None:
            continue
        if max_age_hours is not None and age_hours > max_age_hours:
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

        aqi_value = float(station.aqi)  # type: ignore[arg-type]
        lat_value = float(station.latitude)
        lon_value = float(station.longitude)
        record = (
            age_hours,
            aqi_value,
            lat_value,
            lon_value,
            distance_km,
            raw_weight,
            station.evidence_type,
        )
        existing = latest_by_station.get(station.station_id)
        candidate_key = (record[:4], record[6].value)
        existing_key = (existing[:4], existing[6].value) if existing else None
        if existing_key is None or candidate_key < existing_key:
            latest_by_station[station.station_id] = record

    if not latest_by_station:
        return (), None

    # Deterministic ordering before aggregation (sorted by station_id).
    ordered = sorted(latest_by_station.items(), key=lambda item: item[0])

    total_weight = sum(record[5] for _, record in ordered)
    if total_weight <= 0.0 or not math.isfinite(total_weight):
        return (), None

    weighted: list[WeightedStation] = []
    estimated_aqi = 0.0

    for (
        station_id,
        (age_hours, aqi, _lat, _lon, distance_km, raw_weight, evidence_type),
    ) in ordered:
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
                evidence_type=evidence_type,
            )
        )

    weighted.sort(key=lambda item: (-item.normalized_weight, item.station_id))
    return tuple(weighted), estimated_aqi
