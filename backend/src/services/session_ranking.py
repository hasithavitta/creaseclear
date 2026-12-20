"""Session-specific verdict determination and ground ranking.

Configured operational placeholder thresholds (AQI):
    - FULL_MATCH_SIM: caution >= 100.0, hold >= 150.0
    - HIGH_INTENSITY: caution >= 125.0, hold >= 175.0
    - LIGHT_DRILLS:   caution >= 150.0, hold >= 200.0

Disclaimer:
    DEFAULT_SESSION_THRESHOLDS are configurable engineering placeholders for
    relative session ranking and verdict separation. They are NOT medically
    validated exposure or participation limits, and a GO verdict does not
    represent a medical or guaranteed safety clearance.
"""

from typing import Mapping, Optional, Sequence

from src.models.scoring import (
    ConfidenceLevel,
    FreshnessResult,
    RankedGround,
    ScoringResult,
    SessionThresholds,
    SessionType,
    Verdict,
)

# Configurable operational defaults (not medical/regulatory safety limits).
DEFAULT_SESSION_THRESHOLDS: dict[SessionType, SessionThresholds] = {
    SessionType.FULL_MATCH_SIM: SessionThresholds(caution_aqi=100.0, hold_aqi=150.0),
    SessionType.HIGH_INTENSITY: SessionThresholds(caution_aqi=125.0, hold_aqi=175.0),
    SessionType.LIGHT_DRILLS: SessionThresholds(caution_aqi=150.0, hold_aqi=200.0),
}

_ELIGIBILITY_TIER: dict[Verdict, int] = {
    Verdict.GO: 0,
    Verdict.CAUTION: 0,
    Verdict.HOLD: 1,
    Verdict.UNVERIFIED: 2,
}

_VERDICT_ORDER: dict[Verdict, int] = {
    Verdict.GO: 0,
    Verdict.CAUTION: 1,
    Verdict.HOLD: 2,
    Verdict.UNVERIFIED: 3,
}

_CONFIDENCE_ORDER: dict[ConfidenceLevel, int] = {
    ConfidenceLevel.HIGH: 0,
    ConfidenceLevel.MEDIUM: 1,
    ConfidenceLevel.LOW: 2,
}

_SESSION_INTENSITY_ORDER: dict[SessionType, int] = {
    SessionType.LIGHT_DRILLS: 0,
    SessionType.HIGH_INTENSITY: 1,
    SessionType.FULL_MATCH_SIM: 2,
}


def determine_verdict(
    effective_aqi: Optional[float],
    freshness: FreshnessResult,
    session_type: SessionType,
    thresholds: Optional[Mapping[SessionType, SessionThresholds]] = None,
    confidence: Optional[ConfidenceLevel] = None,
) -> Verdict:
    """Determine operational verdict independently from ground ranking.

    Blocks GO verdicts and returns UNVERIFIED whenever data is missing or stale.
    Safeguard: an otherwise-GO recommendation with LOW confidence is downgraded
    to CAUTION so low-confidence estimates never receive GO.
    """
    if effective_aqi is None or freshness.block_go or freshness.is_stale:
        return Verdict.UNVERIFIED

    active_thresholds = thresholds or DEFAULT_SESSION_THRESHOLDS
    if session_type not in active_thresholds:
        raise ValueError(f"No thresholds configured for session '{session_type}'.")

    session_limits = active_thresholds[session_type]
    if effective_aqi >= session_limits.hold_aqi:
        return Verdict.HOLD
    if effective_aqi >= session_limits.caution_aqi:
        return Verdict.CAUTION
    if confidence == ConfidenceLevel.LOW:
        return Verdict.CAUTION
    return Verdict.GO


def rank_grounds(results: Sequence[ScoringResult]) -> list[RankedGround]:
    """Rank scored grounds primarily by Effective AQI within eligibility tiers.

    Tier 0 (eligible): GO and CAUTION recommendations.
    Tier 1 (ineligible): HOLD recommendations.
    Tier 2 (unverified): UNVERIFIED recommendations.
    Missing Effective AQI is treated as +inf (never 0).
    """

    def _sort_key(
        result: ScoringResult,
    ) -> tuple[int, float, int, int, float, int, str]:
        eligibility_tier = _ELIGIBILITY_TIER[result.verdict]
        aqi_key = (
            result.effective_aqi
            if result.effective_aqi is not None
            else float("inf")
        )
        age_key = (
            result.freshest_age_hours
            if result.freshest_age_hours is not None
            else float("inf")
        )
        return (
            eligibility_tier,
            aqi_key,
            _VERDICT_ORDER[result.verdict],
            _CONFIDENCE_ORDER[result.confidence],
            age_key,
            _SESSION_INTENSITY_ORDER[result.session_type],
            result.ground_id,
        )

    sorted_results = sorted(results, key=_sort_key)
    return [
        RankedGround(rank=index, result=result)
        for index, result in enumerate(sorted_results, start=1)
    ]
