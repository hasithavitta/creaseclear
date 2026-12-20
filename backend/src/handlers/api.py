"""API Gateway HTTP API Lambda handler."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
import logging
import os
from typing import Any, Optional

from src.models.scoring import (
    ConfidenceLevel,
    DataMode,
    Ground,
    RankedGround,
    ScoringFlag,
    ScoringResult,
    StationReading,
    Verdict,
)
from src.services.dynamodb_repository import DynamoDBRepository
from src.services.scoring_engine import ScoringEngine
from src.services.session_mapping import resolve_session_type
from src.services.session_ranking import rank_grounds
from src.services.weighting import weight_stations
from src.services.window_config import (
    DEFAULT_GROUND_TIMEZONE,
    resolve_practice_date,
    resolve_window,
)
from src.services.window_scoring import summarize_window_rankings
from src.utils.geo import parse_utc_timestamp

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

SIMULATED_STALE_AGE_HOURS = 4.5

# Read-time freshness guard: persisted recommendations older than this are
# invalidated to UNVERIFIED rather than served as current. The scheduled
# ingest runs every 15 minutes, so 6h means several missed runs.
RECOMMENDATION_MAX_AGE_HOURS = float(
    os.environ.get("RECOMMENDATION_MAX_AGE_HOURS", "6.0")
)

CORS_HEADERS = {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": "http://localhost:5173",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, Authorization, X-Amz-Date, X-Api-Key, X-Amz-Security-Token",
}


def _json_response(status_code: int, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": CORS_HEADERS,
        "body": json.dumps(payload),
    }


def _parse_json_body(event: dict[str, Any]) -> dict[str, Any]:
    raw_body = event.get("body")
    if not raw_body:
        return {}
    if isinstance(raw_body, dict):
        return raw_body
    if isinstance(raw_body, str):
        parsed = json.loads(raw_body)
        if not isinstance(parsed, dict):
            raise ValueError("Request body must be a JSON object.")
        return parsed
    raise ValueError("Unsupported request body format.")


def _ranking_summary(ranked: list[RankedGround]) -> list[dict[str, Any]]:
    return [
        {
            "rank": item.rank,
            "ground_id": item.result.ground_id,
            "verdict": item.result.verdict.value,
            "confidence": item.result.confidence.value,
            "confidence_percentage": round(item.result.confidence_percentage, 1),
            "estimated_aqi": (
                round(item.result.estimated_aqi, 2)
                if item.result.estimated_aqi is not None
                else None
            ),
            "confidence_penalty": (
                round(item.result.confidence_penalty, 2)
                if item.result.confidence_penalty is not None
                else None
            ),
            "effective_aqi": (
                round(item.result.effective_aqi, 2)
                if item.result.effective_aqi is not None
                else None
            ),
        }
        for item in ranked
    ]


def _extract_ground_snapshot(
    ranked: list[RankedGround], ground_id: str
) -> dict[str, Any]:
    for item in ranked:
        if item.result.ground_id == ground_id:
            payload = item.result.to_dict()
            return {
                "rank": item.rank,
                "confidence": payload["confidence"],
                "confidence_percentage": payload["confidence_percentage"],
                "verdict": payload["verdict"],
                "estimated_aqi": payload["estimated_aqi"],
                "confidence_penalty": payload["confidence_penalty"],
                "effective_aqi": payload["effective_aqi"],
                "flags": payload["flags"],
            }
    raise KeyError(f"Ground '{ground_id}' missing from ranked results.")


def _apply_read_time_freshness(
    result: ScoringResult, now: datetime
) -> ScoringResult:
    """Invalidate persisted recommendations whose evidence is no longer current.

    A record is stale when it was generated too long ago or when its forecast
    validity window has already ended. Stale records are returned as explicit
    UNVERIFIED with null AQI values — never as a current recommendation.
    """
    reasons: list[str] = []
    generated_dt = parse_utc_timestamp(result.generated_at)
    if generated_dt is None:
        reasons.append("unparseable generated_at")
    else:
        age_hours = (now - generated_dt).total_seconds() / 3600.0
        if age_hours > RECOMMENDATION_MAX_AGE_HOURS:
            reasons.append(
                f"generated {age_hours:.1f}h ago (> {RECOMMENDATION_MAX_AGE_HOURS:.1f}h)"
            )
    valid_until_dt = parse_utc_timestamp(result.forecast_valid_until)
    if valid_until_dt is not None and valid_until_dt < now:
        reasons.append("forecast validity window has ended")

    if not reasons:
        return result

    flags = list(result.flags)
    if ScoringFlag.STALE_DATA not in flags:
        flags.append(ScoringFlag.STALE_DATA)
    note = (
        "Recommendation invalidated at read time: "
        + "; ".join(reasons)
        + "."
    )
    explanation = (
        f"{result.explanation} {note}" if result.explanation else note
    )
    return replace(
        result,
        estimated_aqi=None,
        effective_aqi=None,
        confidence_penalty=None,
        confidence=ConfidenceLevel.LOW,
        confidence_percentage=0.0,
        verdict=Verdict.UNVERIFIED,
        flags=tuple(flags),
        contributing_stations=(),
        explanation=explanation,
    )


def handle_get_recommendations(
    query_params: dict[str, Any],
    repository: DynamoDBRepository,
) -> dict[str, Any]:
    """Handle GET /recommendations with optional date, window, and data_mode filters."""
    session_param = query_params.get("session")
    try:
        session_type = resolve_session_type(session_param)
    except ValueError as exc:
        return _json_response(400, {"error": str(exc)})

    date_param = query_params.get("date")
    date_filter: Optional[str] = None
    if date_param is not None:
        if not str(date_param).strip():
            return _json_response(
                400, {"error": "Invalid practice date ''. Expected YYYY-MM-DD."}
            )
        try:
            date_filter = resolve_practice_date(
                str(date_param), DEFAULT_GROUND_TIMEZONE
            )
        except ValueError as exc:
            return _json_response(400, {"error": str(exc)})

    window_param = query_params.get("window")
    window_filter: Optional[str] = None
    if window_param is not None:
        try:
            window_filter = resolve_window(str(window_param)).window_id
        except ValueError as exc:
            return _json_response(400, {"error": str(exc)})

    data_mode_param = query_params.get("data_mode")
    data_mode_filter: Optional[DataMode] = None
    if data_mode_param is not None:
        try:
            data_mode_filter = DataMode(str(data_mode_param).strip().upper())
        except ValueError:
            supported_modes = ", ".join(mode.value for mode in DataMode)
            return _json_response(
                400,
                {
                    "error": (
                        f"Unsupported data_mode '{data_mode_param}'. "
                        f"Supported values: {supported_modes}."
                    )
                },
            )

    results = repository.get_recommendations_by_session(session_type)
    now = datetime.now(timezone.utc)
    results = [_apply_read_time_freshness(r, now) for r in results]
    if date_filter is not None:
        results = [r for r in results if r.practice_date == date_filter]
    if window_filter is not None:
        results = [r for r in results if r.window_id == window_filter]
    if data_mode_filter is not None:
        results = [r for r in results if r.data_mode == data_mode_filter]

    ranked = rank_grounds(results)
    summary = summarize_window_rankings(ranked)

    recommendations = [
        {"rank": item.rank, **item.result.to_dict()} for item in ranked
    ]

    return _json_response(
        200,
        {
            "session": session_param or "bowling",
            "session_type": session_type.value,
            "filters": {
                "date": date_filter,
                "window": window_filter,
                "data_mode": (
                    data_mode_filter.value if data_mode_filter is not None else None
                ),
            },
            "count": len(recommendations),
            "has_eligible_recommendation": summary["has_eligible_recommendation"],
            "best_recommendation": summary["best_recommendation"],
            "selection_reason": summary["selection_reason"],
            "excluded_count": summary["excluded_count"],
            "excluded_recommendations": summary["excluded_recommendations"],
            "recommendations": recommendations,
        },
    )


def handle_demo_stale_station(
    body: dict[str, Any],
    repository: DynamoDBRepository,
    engine: ScoringEngine,
    reference_time: Optional[datetime] = None,
) -> dict[str, Any]:
    """Handle POST /demo/stale-station without mutating persisted snapshots."""
    session_param = body.get("session")
    try:
        session_type = resolve_session_type(session_param)
    except ValueError as exc:
        return _json_response(400, {"error": str(exc)})

    ref_time = reference_time or datetime.now(timezone.utc)
    grounds = repository.list_grounds()
    if not grounds:
        return _json_response(
            404, {"error": "No grounds available for stale-station simulation."}
        )

    requested_ground_id = body.get("ground_id")
    target_ground: Optional[Ground] = None
    if requested_ground_id:
        for ground in grounds:
            if ground.ground_id == requested_ground_id:
                target_ground = ground
                break
        if target_ground is None:
            return _json_response(
                404, {"error": f"Ground '{requested_ground_id}' not found."}
            )
    else:
        target_ground = grounds[0]

    snapshots_by_ground: dict[str, list[StationReading]] = {
        ground.ground_id: repository.get_snapshots_for_ground(ground.ground_id)
        for ground in grounds
    }

    target_snapshots = snapshots_by_ground[target_ground.ground_id]
    weighted_before, _ = weight_stations(
        target_ground, target_snapshots, ref_time,
        max_age_hours=engine.max_fresh_age_hours,
    )
    if not weighted_before:
        return _json_response(
            422,
            {
                "error": (
                    f"Ground '{target_ground.ground_id}' has no valid station "
                    "observations to simulate staleness."
                )
            },
        )

    nearest_station = min(weighted_before, key=lambda st: st.distance_km)
    simulated_observed_at = (
        (ref_time - timedelta(hours=SIMULATED_STALE_AGE_HOURS))
        .isoformat()
        .replace("+00:00", "Z")
    )

    original_observed_at: Optional[str] = None
    simulated_snapshots: list[StationReading] = []
    for reading in target_snapshots:
        if reading.station_id == nearest_station.station_id:
            original_observed_at = reading.observed_at
            simulated_snapshots.append(
                StationReading(
                    station_id=reading.station_id,
                    latitude=reading.latitude,
                    longitude=reading.longitude,
                    aqi=reading.aqi,
                    observed_at=simulated_observed_at,
                )
            )
        else:
            simulated_snapshots.append(reading)

    ranked_before = engine.score_and_rank_grounds(
        grounds=grounds,
        stations_by_ground=snapshots_by_ground,
        session_type=session_type,
        reference_time=ref_time,
    )

    # Filter simulated snapshots to stations that remain fresh (<= max_fresh_age_hours).
    fresh_simulated_snapshots: list[StationReading] = []
    for reading in simulated_snapshots:
        age_hours = None
        if reading.observed_at is not None:
            observed_dt = parse_utc_timestamp(reading.observed_at)
            if observed_dt is not None:
                age_hours = (ref_time - observed_dt).total_seconds() / 3600.0
        if age_hours is not None and 0.0 <= age_hours <= engine.max_fresh_age_hours:
            fresh_simulated_snapshots.append(reading)

    # Verify whether any valid fresh station remains after the staleness simulation.
    fresh_weighted, _ = weight_stations(
        target_ground, fresh_simulated_snapshots, ref_time,
        max_age_hours=engine.max_fresh_age_hours,
    )

    after_results: list[ScoringResult] = []
    for ground in grounds:
        if ground.ground_id != target_ground.ground_id:
            after_results.append(
                engine.score_ground(
                    ground=ground,
                    stations=snapshots_by_ground[ground.ground_id],
                    session_type=session_type,
                    reference_time=ref_time,
                )
            )
        elif fresh_weighted:
            # Fresh valid stations remain: recalculate AQI using only those stations.
            after_results.append(
                engine.score_ground(
                    ground=ground,
                    stations=fresh_simulated_snapshots,
                    session_type=session_type,
                    reference_time=ref_time,
                )
            )
        else:
            # No valid fresh stations remain: do not represent stale AQI as current.
            after_results.append(
                ScoringResult(
                    ground_id=ground.ground_id,
                    session_type=session_type,
                    estimated_aqi=None,
                    effective_aqi=None,
                    confidence=ConfidenceLevel.LOW,
                    confidence_percentage=0.0,
                    verdict=Verdict.UNVERIFIED,
                    flags=(ScoringFlag.STALE_DATA,),
                    contributing_stations=(),
                    generated_at=ref_time.isoformat().replace("+00:00", "Z"),
                    explanation=(
                        "All contributing stations are stale (> 3.0 hours); "
                        "no current AQI estimate is available."
                    ),
                    freshest_age_hours=None,
                )
            )

    ranked_after = rank_grounds(after_results)
    before_snapshot = _extract_ground_snapshot(ranked_before, target_ground.ground_id)
    after_snapshot = _extract_ground_snapshot(ranked_after, target_ground.ground_id)

    if after_snapshot["estimated_aqi"] is None:
        after_snapshot["previous_estimated_aqi"] = before_snapshot["estimated_aqi"]
        after_snapshot["stale_data_label"] = (
            "Stale pre-simulation estimate (excluded from current AQI)"
        )

    return _json_response(
        200,
        {
            "simulated": True,
            "simulation_notice": (
                "Simulated in-memory stale-station scenario. "
                "Original StationSnapshots records were preserved."
            ),
            "ground_id": target_ground.ground_id,
            "session": session_param or "bowling",
            "session_type": session_type.value,
            "affected_station": {
                "station_id": nearest_station.station_id,
                "distance_km": round(nearest_station.distance_km, 4),
                "original_observed_at": original_observed_at,
                "simulated_observed_at": simulated_observed_at,
                "simulated_age_hours": SIMULATED_STALE_AGE_HOURS,
            },
            "before": before_snapshot,
            "after": after_snapshot,
            "ranking_before": _ranking_summary(ranked_before),
            "ranking_after": _ranking_summary(ranked_after),
        },
    )


def dispatch_request(
    event: dict[str, Any],
    repository: Optional[DynamoDBRepository] = None,
    engine: Optional[ScoringEngine] = None,
) -> dict[str, Any]:
    """Route HTTP API requests to the appropriate handler."""
    http_info = event.get("requestContext", {}).get("http", {})
    method = (
        http_info.get("method") or event.get("httpMethod") or ""
    ).upper()
    path = (event.get("rawPath") or event.get("path") or "").rstrip("/")

    if method == "OPTIONS":
        return _json_response(200, {"message": "OK"})

    repo = repository or DynamoDBRepository()
    scoring_engine = engine or ScoringEngine()

    if method == "GET" and path == "/recommendations":
        query_params = event.get("queryStringParameters") or {}
        return handle_get_recommendations(query_params, repo)

    if method == "POST" and path == "/demo/stale-station":
        try:
            body = _parse_json_body(event)
        except (ValueError, json.JSONDecodeError) as exc:
            return _json_response(400, {"error": f"Invalid JSON body: {exc}"})

        raw_ref = body.get("reference_time")
        ref_time = parse_utc_timestamp(raw_ref) if isinstance(raw_ref, str) else None
        return handle_demo_stale_station(
            body=body,
            repository=repo,
            engine=scoring_engine,
            reference_time=ref_time,
        )

    return _json_response(404, {"error": f"Route not found: {method} {path}"})


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Handle HTTP API requests for CreaseClear endpoints."""
    try:
        return dispatch_request(event)
    except Exception as exc:
        logger.exception("Unhandled error in ApiLambda.")
        return _json_response(500, {"error": str(exc)})
