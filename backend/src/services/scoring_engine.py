"""Main orchestration for the CreaseClear reliability scoring engine."""

from datetime import datetime, timezone
from typing import Iterable, Mapping, Optional, Sequence

from src.models.scoring import (
    ConfidenceLevel,
    DisagreementResult,
    EvidenceType,
    FreshnessResult,
    Ground,
    RankedGround,
    ScoringFlag,
    ScoringResult,
    SessionThresholds,
    SessionType,
    StationReading,
    WeightedStation,
)
from src.services.disagreement import (
    DEFAULT_NEARBY_RADIUS_KM,
    DEFAULT_VARIANCE_THRESHOLD_AQI,
    detect_disagreement,
)
from src.services.freshness import DEFAULT_MAX_FRESH_AGE_HOURS, evaluate_freshness
from src.services.scoring_config import (
    DEFAULT_CONFIDENCE_PENALTIES,
    get_confidence_penalty,
)
from src.services.session_ranking import (
    DEFAULT_SESSION_THRESHOLDS,
    determine_verdict,
    rank_grounds,
)
from src.services.weighting import weight_stations

STALE_CONFIDENCE_CAP_PERCENTAGE = 35.0
SINGLE_STATION_PENALTY = 15.0
HIGH_VARIANCE_PENALTY = 30.0


def compute_confidence(
    stations: Sequence[WeightedStation],
    freshness: FreshnessResult,
    disagreement: DisagreementResult,
    max_fresh_age_hours: float = DEFAULT_MAX_FRESH_AGE_HOURS,
) -> tuple[ConfidenceLevel, float]:
    """Compute qualitative confidence level and an operational heuristic percentage.

    Note: The percentage is a deterministic heuristic derived from freshness,
    station coverage, and nearby agreement—not a calibrated probability.
    """
    if freshness.freshest_age_hours is None or not stations:
        return ConfidenceLevel.LOW, 0.0

    if freshness.freshest_age_hours <= max_fresh_age_hours:
        freshness_ratio = freshness.freshest_age_hours / max_fresh_age_hours
        score = 100.0 - (freshness_ratio * 45.0)
    else:
        overage = freshness.freshest_age_hours - max_fresh_age_hours
        score = max(5.0, STALE_CONFIDENCE_CAP_PERCENTAGE - (overage * 5.0))

    if len(stations) == 1:
        score -= SINGLE_STATION_PENALTY

    if disagreement.has_disagreement:
        score -= HIGH_VARIANCE_PENALTY

    score = max(0.0, min(100.0, score))

    if freshness.confidence_cap == ConfidenceLevel.LOW:
        score = min(score, STALE_CONFIDENCE_CAP_PERCENTAGE)
        return ConfidenceLevel.LOW, round(score, 1)

    if score >= 75.0:
        level = ConfidenceLevel.HIGH
    elif score >= 40.0:
        level = ConfidenceLevel.MEDIUM
    else:
        level = ConfidenceLevel.LOW

    return level, round(score, 1)


class ScoringEngine:
    """Coordinates spatiotemporal weighting, freshness, disagreement, and ranking."""

    def __init__(
        self,
        max_fresh_age_hours: float = DEFAULT_MAX_FRESH_AGE_HOURS,
        nearby_radius_km: float = DEFAULT_NEARBY_RADIUS_KM,
        variance_threshold_aqi: float = DEFAULT_VARIANCE_THRESHOLD_AQI,
        session_thresholds: Optional[Mapping[SessionType, SessionThresholds]] = None,
        confidence_penalties: Optional[Mapping[ConfidenceLevel, float]] = None,
    ) -> None:
        self.max_fresh_age_hours = max_fresh_age_hours
        self.nearby_radius_km = nearby_radius_km
        self.variance_threshold_aqi = variance_threshold_aqi
        self.session_thresholds = session_thresholds or DEFAULT_SESSION_THRESHOLDS
        self.confidence_penalties = (
            confidence_penalties or DEFAULT_CONFIDENCE_PENALTIES
        )

    def score_ground(
        self,
        ground: Ground,
        stations: Iterable[StationReading],
        session_type: SessionType,
        reference_time: Optional[datetime] = None,
    ) -> ScoringResult:
        """Score a single cricket ground for a given session type."""
        ref_time = (
            reference_time.astimezone(timezone.utc)
            if reference_time is not None and reference_time.tzinfo is not None
            else (
                reference_time.replace(tzinfo=timezone.utc)
                if reference_time is not None
                else datetime.now(timezone.utc)
            )
        )

        # Contributors: latest valid observation per station, fresh only.
        weighted_stations, estimated_aqi = weight_stations(
            ground=ground,
            stations=stations,
            reference_time=ref_time,
            max_age_hours=self.max_fresh_age_hours,
        )
        # Freshness is evaluated over ALL valid observations (including stale
        # ones) so an all-stale ground still reports STALE_DATA rather than
        # being silently treated as having no data at all.
        valid_stations, _ = weight_stations(
            ground=ground,
            stations=stations,
            reference_time=ref_time,
            max_age_hours=None,
        )
        freshness = evaluate_freshness(
            stations=valid_stations,
            max_age_hours=self.max_fresh_age_hours,
        )
        disagreement = detect_disagreement(
            stations=weighted_stations,
            nearby_radius_km=self.nearby_radius_km,
            variance_threshold_aqi=self.variance_threshold_aqi,
        )

        confidence, confidence_pct = compute_confidence(
            stations=weighted_stations,
            freshness=freshness,
            disagreement=disagreement,
            max_fresh_age_hours=self.max_fresh_age_hours,
        )

        if estimated_aqi is None:
            confidence_penalty: Optional[float] = None
            effective_aqi: Optional[float] = None
        else:
            confidence_penalty = get_confidence_penalty(
                confidence, self.confidence_penalties
            )
            effective_aqi = estimated_aqi + confidence_penalty

        verdict = determine_verdict(
            effective_aqi=effective_aqi,
            freshness=freshness,
            session_type=session_type,
            thresholds=self.session_thresholds,
            confidence=confidence,
        )

        flags: list[ScoringFlag] = list(freshness.flags) + list(disagreement.flags)
        if len(weighted_stations) == 1:
            flags.append(ScoringFlag.SINGLE_STATION)

        # Evidence type is derived from the contributing readings: a single
        # homogeneous set propagates its type (OBSERVATION or SIMULATED);
        # mixed or empty contributor sets default to OBSERVATION.
        contributor_types = {st.evidence_type for st in weighted_stations}
        result_evidence_type = (
            next(iter(contributor_types))
            if len(contributor_types) == 1
            else EvidenceType.OBSERVATION
        )

        return ScoringResult(
            ground_id=ground.ground_id,
            session_type=session_type,
            estimated_aqi=estimated_aqi,
            effective_aqi=effective_aqi,
            confidence=confidence,
            confidence_percentage=confidence_pct,
            verdict=verdict,
            flags=tuple(flags),
            contributing_stations=weighted_stations,
            generated_at=ref_time.isoformat().replace("+00:00", "Z"),
            explanation=disagreement.explanation,
            freshest_age_hours=freshness.freshest_age_hours,
            confidence_penalty=confidence_penalty,
            evidence_type=result_evidence_type,
        )

    def score_and_rank_grounds(
        self,
        grounds: Sequence[Ground],
        stations_by_ground: Mapping[str, Iterable[StationReading]],
        session_type: SessionType,
        reference_time: Optional[datetime] = None,
    ) -> list[RankedGround]:
        """Score multiple grounds for a session type and return ranked results."""
        results = [
            self.score_ground(
                ground=ground,
                stations=stations_by_ground.get(ground.ground_id, ()),
                session_type=session_type,
                reference_time=reference_time,
            )
            for ground in grounds
        ]
        return rank_grounds(results)
