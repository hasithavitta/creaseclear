"""Time-window-aware scoring workflow and ranking summary helpers."""

from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any, Mapping, Optional, Sequence

from src.models.scoring import (
    ConfidenceLevel,
    DataMode,
    Ground,
    RankedGround,
    ScoringFlag,
    ScoringResult,
    SessionType,
    StationReading,
    Verdict,
)
from src.services.scoring_engine import ScoringEngine
from src.services.session_ranking import rank_grounds
from src.services.simulated_scenarios import (
    SIMULATED_PROVIDER_NAME,
    get_simulated_window_stations,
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
    valid_from: Optional[str] = None
    valid_until: Optional[str] = None

    @property
    def effective_issued_at(self) -> Optional[str]:
        """Return issued_at, falling back to forecast_generated_at."""
        return self.issued_at or self.forecast_generated_at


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
        issued_at = forecast_input.effective_issued_at
        # Evaluate forecast freshness against forecast issue time (issued_at),
        # not the future target window timestamps (valid_from/valid_until).
        forecast_stations = [
            StationReading(
                station_id=st.station_id,
                latitude=st.latitude,
                longitude=st.longitude,
                aqi=st.aqi,
                observed_at=issued_at,
            )
            for st in forecast_input.stations
        ]
        base_result = scoring_engine.score_ground(
            ground=ground,
            stations=forecast_stations,
            session_type=session_type,
            reference_time=ref_time,
        )
        data_mode = (
            DataMode.CACHED if forecast_input.is_cached else DataMode.LIVE
        )
        source_provider: Optional[str] = forecast_input.provider
        source_timestamp: Optional[str] = issued_at
        forecast_valid_from = forecast_input.valid_from or window_start
        forecast_valid_until = forecast_input.valid_until or window_end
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
