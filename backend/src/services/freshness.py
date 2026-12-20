"""Freshness enforcement for air-quality station observations."""

from typing import Sequence

from src.models.scoring import (
    ConfidenceLevel,
    FreshnessResult,
    ScoringFlag,
    WeightedStation,
)

DEFAULT_MAX_FRESH_AGE_HOURS = 3.0


def evaluate_freshness(
    stations: Sequence[WeightedStation],
    max_age_hours: float = DEFAULT_MAX_FRESH_AGE_HOURS,
) -> FreshnessResult:
    """Evaluate station freshness and enforce stale-data guardrails.

    If no valid stations exist or the freshest station exceeds max_age_hours
    (default 3 hours), confidence is capped at LOW and GO verdicts are blocked.
    """
    if max_age_hours < 0.0:
        raise ValueError("max_age_hours cannot be negative.")

    if not stations:
        return FreshnessResult(
            freshest_age_hours=None,
            is_stale=True,
            confidence_cap=ConfidenceLevel.LOW,
            block_go=True,
            flags=(ScoringFlag.NO_VALID_DATA,),
        )

    freshest_age = min(station.age_hours for station in stations)
    if freshest_age > max_age_hours:
        return FreshnessResult(
            freshest_age_hours=freshest_age,
            is_stale=True,
            confidence_cap=ConfidenceLevel.LOW,
            block_go=True,
            flags=(ScoringFlag.STALE_DATA,),
        )

    return FreshnessResult(
        freshest_age_hours=freshest_age,
        is_stale=False,
        confidence_cap=None,
        block_go=False,
        flags=(),
    )
