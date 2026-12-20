"""Disagreement detection across nearby contributing monitoring stations."""

from typing import Sequence

from src.models.scoring import DisagreementResult, ScoringFlag, WeightedStation

DEFAULT_NEARBY_RADIUS_KM = 25.0
DEFAULT_VARIANCE_THRESHOLD_AQI = 60.0


def detect_disagreement(
    stations: Sequence[WeightedStation],
    nearby_radius_km: float = DEFAULT_NEARBY_RADIUS_KM,
    variance_threshold_aqi: float = DEFAULT_VARIANCE_THRESHOLD_AQI,
) -> DisagreementResult:
    """Compare nearby contributing stations and flag high AQI variance.

    Station selection:
        Selects all valid contributing stations whose distance from the cricket
        ground (``WeightedStation.distance_km``) is <= ``nearby_radius_km``
        (default 25.0 km measured from the ground, not pairwise between stations).

    Spread & flag semantics:
        If at least two stations are within the radius, computes
        ``spread = max(aqi) - min(aqi)``. When ``spread > variance_threshold_aqi``
        (strictly greater than 60.0 AQI by default), attaches ``HIGH_VARIANCE``
        with an explanation naming the min/max stations while preserving the
        weighted AQI estimate.
    """
    if nearby_radius_km < 0.0 or variance_threshold_aqi < 0.0:
        raise ValueError(
            "nearby_radius_km and variance_threshold_aqi must be non-negative."
        )

    nearby = [
        station for station in stations if station.distance_km <= nearby_radius_km
    ]
    station_ids = tuple(station.station_id for station in nearby)

    if len(nearby) < 2:
        return DisagreementResult(
            has_disagreement=False,
            spread_aqi=None,
            compared_station_ids=station_ids,
            explanation=None,
            flags=(),
        )

    min_station = min(nearby, key=lambda station: station.aqi)
    max_station = max(nearby, key=lambda station: station.aqi)
    spread = max_station.aqi - min_station.aqi

    if spread > variance_threshold_aqi:
        explanation = (
            f"Nearby station AQI readings differ by {spread:.1f} AQI "
            f"({min_station.station_id}: {min_station.aqi:.1f} vs "
            f"{max_station.station_id}: {max_station.aqi:.1f} within "
            f"{nearby_radius_km:.1f} km), exceeding the "
            f"{variance_threshold_aqi:.1f} AQI threshold. "
            "Weighted estimate preserved."
        )
        return DisagreementResult(
            has_disagreement=True,
            spread_aqi=spread,
            compared_station_ids=station_ids,
            explanation=explanation,
            flags=(ScoringFlag.HIGH_VARIANCE,),
        )

    return DisagreementResult(
        has_disagreement=False,
        spread_aqi=spread,
        compared_station_ids=station_ids,
        explanation=None,
        flags=(),
    )
