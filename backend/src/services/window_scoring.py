"""Time-window-aware scoring workflow and ranking summary helpers."""

from dataclasses import dataclass, replace
from datetime import datetime, timezone
import math
from typing import Any, Mapping, Optional, Sequence

from src.models.scoring import (
    ConfidenceLevel,
    DataMode,
    EvidenceType,
    FreshnessResult,
    Ground,
    RankedGround,
    ScoringFlag,
    ScoringResult,
    SessionType,
    StationReading,
    Verdict,
    WeightedStation,
)
from src.services.disagreement import detect_disagreement
from src.services.scoring_config import get_confidence_penalty
from src.services.scoring_engine import ScoringEngine, compute_confidence
from src.services.session_ranking import determine_verdict, rank_grounds
from src.services.simulated_scenarios import (
    SIMULATED_PROVIDER_NAME,
    get_simulated_window_stations,
)
from src.services.weighting import DISTANCE_EXPONENT, DISTANCE_OFFSET_KM
from src.utils.geo import (
    haversine_km,
    is_valid_coordinates,
    is_valid_number,
    parse_utc_timestamp,
)
from src.services.window_config import (
    DEFAULT_GROUND_TIMEZONE,
    DEFAULT_PRACTICE_WINDOWS,
    PracticeWindow,
    compute_window_bounds,
    resolve_ground_timezone,
    resolve_practice_date,
)

ELIGIBLE_VERDICTS = frozenset({Verdict.GO, Verdict.CAUTION})

# Forecast evidence safeguards (prototype assumptions, not calibrated values):
# - A forecast is decision-relevant only within FORECAST_MAX_ISSUE_AGE_HOURS of
#   its best-available vintage timestamp (true model issue time when the
#   provider reports one, otherwise retrieval time). This is vintage-age
#   semantics for model output — distinct from the 3-hour physical-station
#   freshness cutoff, which does not apply to forecasts.
# - Temporal weight decays over FORECAST_TIME_DECAY_HOURS of issue age.
# - Model forecasts are capped at MEDIUM confidence: grid-point model output
#   has no observational verification, so HIGH confidence is reserved for
#   fresh multi-station physical observations.
FORECAST_MAX_ISSUE_AGE_HOURS = 3.0
FORECAST_TIME_DECAY_HOURS = 6.0
FORECAST_CONFIDENCE_CAP = ConfidenceLevel.MEDIUM
FORECAST_CONFIDENCE_CAP_PCT = 74.9


@dataclass(frozen=True)
class ForecastWindowInput:
    """Forecast-backed station readings for a specific ground and window.

    Distinguishes forecast ``issued_at`` (when the forecast was published) from
    ``valid_from`` and ``valid_until`` (the target future practice window).
    """

    stations: Sequence[StationReading]
    provider: str
    forecast_generated_at: Optional[str] = None
    is_cached: bool = False
    issued_at: Optional[str] = None
    retrieved_at: Optional[str] = None
    valid_from: Optional[str] = None
    valid_until: Optional[str] = None
    model: Optional[str] = None
    # Model-specific vintage-age limit; None falls back to the default
    # FORECAST_MAX_ISSUE_AGE_HOURS. When a provider cannot report a true
    # model issue/initialization time, this is a RETRIEVAL-AGE policy —
    # it bounds how old our copy of the forecast is, not the model cycle.
    max_issue_age_hours: Optional[float] = None
    # AQI standard identifier for the forecast values (e.g. US EPA AQI
    # derived from PM2.5). None means the standard is unspecified.
    aqi_standard: Optional[str] = None

    @property
    def effective_issued_at(self) -> Optional[str]:
        """Return issued_at, falling back to forecast_generated_at."""
        return self.issued_at or self.forecast_generated_at

    @property
    def vintage_at(self) -> Optional[str]:
        """Best-available evidence vintage timestamp.

        Prefers the true model issue time; falls back to retrieval time,
        then forecast generation time. Retrieval time is NEVER presented
        as a verified model initialization time.
        """
        return (
            self.issued_at
            or self.retrieved_at
            or self.forecast_generated_at
        )


def build_recommendation_id(
    ground_id: str,
    session_type: SessionType,
    practice_date: str,
    window_id: str,
) -> str:
    """Construct a unique recommendation identifier for ground/session/date/window."""
    return f"{ground_id}#{session_type.value}#{practice_date}#{window_id}"


def _build_default_explanation(
    result: ScoringResult,
    window: PracticeWindow,
    data_mode: DataMode,
) -> str:
    prefix = "[SIMULATED] " if data_mode == DataMode.SIMULATED else ""
    if result.explanation:
        return f"{prefix}{result.explanation}"
    if result.effective_aqi is None:
        return (
            f"{prefix}Window {window.window_id} ({window.start_time}-{window.end_time}) "
            f"is {result.verdict.value} due to missing or stale data."
        )
    return (
        f"{prefix}Window {window.window_id} ({window.start_time}-{window.end_time}) "
        f"scored {result.verdict.value} with Effective AQI {result.effective_aqi:.1f} "
        f"(Estimated {result.estimated_aqi:.1f} + {result.confidence_penalty:.0f} "
        f"{result.confidence.value} confidence penalty)."
    )


def _unverified_forecast_result(
    ground: Ground,
    session_type: SessionType,
    reference_time: datetime,
    flags: tuple[ScoringFlag, ...],
    explanation: str,
    forecast_input: "ForecastWindowInput",
) -> ScoringResult:
    """Honest UNVERIFIED result for unusable forecast input."""
    return ScoringResult(
        ground_id=ground.ground_id,
        session_type=session_type,
        estimated_aqi=None,
        confidence_penalty=None,
        effective_aqi=None,
        confidence=ConfidenceLevel.LOW,
        confidence_percentage=0.0,
        verdict=Verdict.UNVERIFIED,
        flags=flags,
        contributing_stations=(),
        generated_at=reference_time.isoformat().replace("+00:00", "Z"),
        explanation=explanation,
        freshest_age_hours=None,
        evidence_type=EvidenceType.MODEL_FORECAST,
        source_provider=forecast_input.provider,
        source_timestamp=forecast_input.vintage_at,
        source_model=forecast_input.model,
        aqi_standard=forecast_input.aqi_standard,
    )


def _score_model_forecast(
    ground: Ground,
    forecast_input: ForecastWindowInput,
    session_type: SessionType,
    reference_time: datetime,
    engine: ScoringEngine,
) -> ScoringResult:
    """Score model-generated forecast evidence (MODEL_FORECAST).

    Forecast grid points are NOT physical monitoring stations: they bypass
    the observation pipeline's station-freshness semantics. Instead, forecast
    vintage is measured from ``issued_at`` (never the future ``valid_*``
    window), issue age beyond FORECAST_MAX_ISSUE_AGE_HOURS yields an honest
    UNVERIFIED result, and confidence is capped at MEDIUM.
    """
    ref_time = (
        reference_time.astimezone(timezone.utc)
        if reference_time.tzinfo is not None
        else reference_time.replace(tzinfo=timezone.utc)
    )
    generated_at = ref_time.isoformat().replace("+00:00", "Z")
    vintage_at = forecast_input.vintage_at
    vintage_dt = parse_utc_timestamp(vintage_at) if vintage_at else None
    provider_label = forecast_input.provider or "unknown-provider"

    if vintage_dt is None:
        return _unverified_forecast_result(
            ground,
            session_type,
            ref_time,
            (ScoringFlag.NO_VALID_DATA,),
            (
                f"Model forecast from {provider_label} has no valid issue "
                "or retrieval timestamp; forecast freshness cannot be verified."
            ),
            forecast_input,
        )

    issue_age_hours = (ref_time - vintage_dt).total_seconds() / 3600.0
    max_issue_age = (
        forecast_input.max_issue_age_hours
        if forecast_input.max_issue_age_hours is not None
        else FORECAST_MAX_ISSUE_AGE_HOURS
    )
    if issue_age_hours < 0.0:
        return _unverified_forecast_result(
            ground,
            session_type,
            ref_time,
            (ScoringFlag.NO_VALID_DATA,),
            (
                f"Model forecast from {provider_label} has a vintage "
                "timestamp in the future; forecast cannot be trusted."
            ),
            forecast_input,
        )
    if issue_age_hours > max_issue_age:
        age_basis = (
            "issue time" if forecast_input.issued_at else "retrieval time"
        )
        return _unverified_forecast_result(
            ground,
            session_type,
            ref_time,
            (ScoringFlag.STALE_DATA,),
            (
                f"Model forecast from {provider_label} is "
                f"{issue_age_hours:.1f}h old by {age_basis}, exceeding the "
                f"{max_issue_age:.1f}h forecast vintage limit "
                "(retrieval-age policy when model issue time is "
                "unavailable); no current estimate is available."
            ),
            forecast_input,
        )

    # Deterministic dedupe: one contribution per forecast grid-point id.
    sorted_stations = sorted(
        forecast_input.stations, key=lambda s: s.station_id
    )
    seen_ids: set[str] = set()
    unique_stations = [
        s for s in sorted_stations if not (s.station_id in seen_ids or seen_ids.add(s.station_id))
    ]

    temporal_term = math.exp(-issue_age_hours / FORECAST_TIME_DECAY_HOURS)
    candidates: list[tuple[str, float, float, float, float]] = []
    for st in unique_stations:
        if not is_valid_coordinates(st.latitude, st.longitude):
            continue
        if not is_valid_number(st.aqi) or float(st.aqi) < 0.0:  # type: ignore[arg-type]
            continue
        assert st.latitude is not None and st.longitude is not None
        distance_km = haversine_km(
            ground.latitude,
            ground.longitude,
            float(st.latitude),
            float(st.longitude),
        )
        raw_weight = temporal_term / (
            (distance_km + DISTANCE_OFFSET_KM) ** DISTANCE_EXPONENT
        )
        if raw_weight <= 0.0 or not math.isfinite(raw_weight):
            continue
        candidates.append(
            (st.station_id, distance_km, float(st.aqi), raw_weight)  # type: ignore[arg-type]
        )

    if not candidates:
        return _unverified_forecast_result(
            ground,
            session_type,
            ref_time,
            (ScoringFlag.NO_VALID_DATA,),
            (
                f"Model forecast from {provider_label} contains no valid "
                "grid-point readings for this ground."
            ),
            forecast_input,
        )

    total_weight = sum(item[3] for item in candidates)
    if total_weight <= 0.0 or not math.isfinite(total_weight):
        return _unverified_forecast_result(
            ground,
            session_type,
            ref_time,
            (ScoringFlag.NO_VALID_DATA,),
            (
                f"Model forecast from {provider_label} produced no usable "
                "evidence weight for this ground."
            ),
            forecast_input,
        )

    weighted: list[WeightedStation] = []
    estimated_aqi = 0.0
    for station_id, distance_km, aqi, raw_weight in candidates:
        normalized_weight = raw_weight / total_weight
        estimated_aqi += normalized_weight * aqi
        weighted.append(
            WeightedStation(
                station_id=station_id,
                distance_km=distance_km,
                age_hours=issue_age_hours,
                aqi=aqi,
                raw_weight=raw_weight,
                normalized_weight=normalized_weight,
                evidence_type=EvidenceType.MODEL_FORECAST,
            )
        )
    weighted_tuple = tuple(weighted)

    # Forecast "freshness" = issue vintage (already bounded above); the
    # physical-station 3h cutoff does not apply to model output.
    freshness = FreshnessResult(
        freshest_age_hours=issue_age_hours,
        is_stale=False,
        confidence_cap=None,
        block_go=False,
        flags=(),
    )
    disagreement = detect_disagreement(
        stations=weighted_tuple,
        nearby_radius_km=engine.nearby_radius_km,
        variance_threshold_aqi=engine.variance_threshold_aqi,
    )
    confidence, confidence_pct = compute_confidence(
        stations=weighted_tuple,
        freshness=freshness,
        disagreement=disagreement,
        max_fresh_age_hours=max_issue_age,
    )
    # Forecast safeguard: model output is never HIGH confidence.
    if confidence == ConfidenceLevel.HIGH:
        confidence = FORECAST_CONFIDENCE_CAP
        confidence_pct = min(confidence_pct, FORECAST_CONFIDENCE_CAP_PCT)

    confidence_penalty = get_confidence_penalty(
        confidence, engine.confidence_penalties
    )
    effective_aqi = estimated_aqi + confidence_penalty
    verdict = determine_verdict(
        effective_aqi=effective_aqi,
        freshness=freshness,
        session_type=session_type,
        thresholds=engine.session_thresholds,
        confidence=confidence,
    )

    flags: list[ScoringFlag] = list(disagreement.flags)
    if len(weighted_tuple) == 1:
        flags.append(ScoringFlag.SINGLE_STATION)

    model_label = (
        f", model {forecast_input.model}" if forecast_input.model else ""
    )
    if forecast_input.issued_at:
        vintage_note = f"issued {forecast_input.issued_at}"
    else:
        vintage_note = (
            f"retrieved {forecast_input.retrieved_at or vintage_at} "
            "(model issue time unavailable)"
        )
    aqi_note = (
        f" AQI standard: {forecast_input.aqi_standard}."
        if forecast_input.aqi_standard
        else ""
    )
    explanation = (
        f"Model-generated forecast from {provider_label}{model_label} "
        f"{vintage_note} ({issue_age_hours:.1f}h old); forecast validity "
        f"{forecast_input.valid_from or 'n/a'} to "
        f"{forecast_input.valid_until or 'n/a'}.{aqi_note} Forecast "
        "confidence capped at MEDIUM — model grid output is not a "
        "physical station observation."
    )
    if disagreement.explanation:
        explanation = f"{explanation} {disagreement.explanation}"

    return ScoringResult(
        ground_id=ground.ground_id,
        session_type=session_type,
        estimated_aqi=estimated_aqi,
        confidence_penalty=confidence_penalty,
        effective_aqi=effective_aqi,
        confidence=confidence,
        confidence_percentage=confidence_pct,
        verdict=verdict,
        flags=tuple(flags),
        contributing_stations=weighted_tuple,
        generated_at=generated_at,
        explanation=explanation,
        freshest_age_hours=issue_age_hours,
        evidence_type=EvidenceType.MODEL_FORECAST,
        source_provider=forecast_input.provider,
        source_timestamp=vintage_at,
        source_model=forecast_input.model,
        aqi_standard=forecast_input.aqi_standard,
    )


def score_ground_window(
    ground: Ground,
    session_type: SessionType,
    window: PracticeWindow,
    practice_date: Optional[str] = None,
    forecast_input: Optional[ForecastWindowInput] = None,
    allow_simulated: bool = True,
    engine: Optional[ScoringEngine] = None,
    reference_time: Optional[datetime] = None,
    default_timezone: str = DEFAULT_GROUND_TIMEZONE,
) -> ScoringResult:
    """Score a single ground/window/session combination without duplicating scoring math."""
    scoring_engine = engine or ScoringEngine()
    ref_time = (
        reference_time.astimezone(timezone.utc)
        if reference_time is not None and reference_time.tzinfo is not None
        else (
            reference_time.replace(tzinfo=timezone.utc)
            if reference_time is not None
            else datetime.now(timezone.utc)
        )
    )
    tz_name = resolve_ground_timezone(ground.timezone, default_timezone)
    resolved_date = resolve_practice_date(practice_date, tz_name, ref_time)
    window_start, window_end = compute_window_bounds(resolved_date, window, tz_name)
    rec_id = build_recommendation_id(
        ground.ground_id, session_type, resolved_date, window.window_id
    )

    forecast_valid_from: Optional[str] = None
    forecast_valid_until: Optional[str] = None

    if forecast_input is not None:
        # Forecast evidence is scored by the dedicated MODEL_FORECAST path —
        # never silently passed through the physical-station observation
        # pipeline. Issue time stays separate from forecast validity.
        base_result = _score_model_forecast(
            ground=ground,
            forecast_input=forecast_input,
            session_type=session_type,
            reference_time=ref_time,
            engine=scoring_engine,
        )
        data_mode = (
            DataMode.CACHED if forecast_input.is_cached else DataMode.LIVE
        )
        forecast_valid_from = forecast_input.valid_from or window_start
        forecast_valid_until = forecast_input.valid_until or window_end
        return replace(
            base_result,
            recommendation_id=rec_id,
            window_id=window.window_id,
            window_start=window_start,
            window_end=window_end,
            practice_date=resolved_date,
            timezone=tz_name,
            data_mode=data_mode,
            forecast_valid_from=forecast_valid_from,
            forecast_valid_until=forecast_valid_until,
        )
    elif allow_simulated:
        sim_stations = get_simulated_window_stations(
            ground=ground,
            window_id=window.window_id,
            practice_date=resolved_date,
            reference_time=ref_time,
        )
        base_result = scoring_engine.score_ground(
            ground=ground,
            stations=sim_stations,
            session_type=session_type,
            reference_time=ref_time,
        )
        data_mode = DataMode.SIMULATED
        source_provider = SIMULATED_PROVIDER_NAME
        source_timestamp = ref_time.isoformat().replace("+00:00", "Z")
    else:
        # Case C: No forecast provider and simulation disabled -> never treat
        # current observations as a future forecast.
        return ScoringResult(
            recommendation_id=rec_id,
            ground_id=ground.ground_id,
            session_type=session_type,
            window_id=window.window_id,
            window_start=window_start,
            window_end=window_end,
            practice_date=resolved_date,
            timezone=tz_name,
            estimated_aqi=None,
            confidence_penalty=None,
            effective_aqi=None,
            confidence=ConfidenceLevel.LOW,
            confidence_percentage=0.0,
            verdict=Verdict.UNVERIFIED,
            flags=(ScoringFlag.NO_VALID_DATA,),
            contributing_stations=(),
            data_mode=DataMode.LIVE,
            source_provider=None,
            source_timestamp=None,
            generated_at=ref_time.isoformat().replace("+00:00", "Z"),
            explanation=(
                "No forecast provider available for this practice window; "
                "current station observations are not treated as future forecasts."
            ),
            freshest_age_hours=None,
        )

    return replace(
        base_result,
        recommendation_id=rec_id,
        window_id=window.window_id,
        window_start=window_start,
        window_end=window_end,
        practice_date=resolved_date,
        timezone=tz_name,
        data_mode=data_mode,
        source_provider=source_provider,
        source_timestamp=source_timestamp,
        forecast_valid_from=forecast_valid_from,
        forecast_valid_until=forecast_valid_until,
        explanation=_build_default_explanation(base_result, window, data_mode),
    )


def score_windows(
    grounds: Sequence[Ground],
    session_type: SessionType,
    practice_date: Optional[str] = None,
    windows: Optional[Mapping[str, PracticeWindow]] = None,
    forecast_inputs: Optional[Mapping[tuple[str, str], ForecastWindowInput]] = None,
    allow_simulated: bool = True,
    engine: Optional[ScoringEngine] = None,
    reference_time: Optional[datetime] = None,
) -> list[RankedGround]:
    """Score and rank all (ground, window) combinations for a session type."""
    active_windows = windows or DEFAULT_PRACTICE_WINDOWS
    forecasts = forecast_inputs or {}
    results: list[ScoringResult] = []

    for ground in grounds:
        for window in active_windows.values():
            forecast = forecasts.get((ground.ground_id, window.window_id))
            results.append(
                score_ground_window(
                    ground=ground,
                    session_type=session_type,
                    window=window,
                    practice_date=practice_date,
                    forecast_input=forecast,
                    allow_simulated=allow_simulated,
                    engine=engine,
                    reference_time=reference_time,
                )
            )

    return rank_grounds(results)


def summarize_window_rankings(ranked: Sequence[RankedGround]) -> dict[str, Any]:
    """Summarize best eligible recommendation, excluded items, and rationale."""
    excluded = [
        {
            "recommendation_id": item.result.recommendation_id,
            "ground_id": item.result.ground_id,
            "window_id": item.result.window_id,
            "verdict": item.result.verdict.value,
            "reason": item.result.explanation
            or f"Excluded due to {item.result.verdict.value} verdict.",
        }
        for item in ranked
        if item.result.verdict not in ELIGIBLE_VERDICTS
    ]

    if ranked and ranked[0].result.verdict in ELIGIBLE_VERDICTS:
        best = ranked[0]
        best_payload: Optional[dict[str, Any]] = {
            "rank": best.rank,
            **best.result.to_dict(),
        }
        selection_reason = (
            f"Selected {best.result.ground_id} ({best.result.window_id}) with lowest "
            f"eligible Effective AQI ({best.result.effective_aqi:.1f}) and "
            f"{best.result.verdict.value} verdict."
            if best.result.effective_aqi is not None
            else f"Selected {best.result.ground_id} ({best.result.window_id})."
        )
        return {
            "has_eligible_recommendation": True,
            "best_recommendation": best_payload,
            "selection_reason": selection_reason,
            "excluded_count": len(excluded),
            "excluded_recommendations": excluded,
        }

    return {
        "has_eligible_recommendation": False,
        "best_recommendation": None,
        "selection_reason": (
            "No eligible recommendation available: all candidates are HOLD or UNVERIFIED."
        ),
        "excluded_count": len(excluded),
        "excluded_recommendations": excluded,
    }
