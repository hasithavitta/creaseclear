"""Scheduled ingestion and scoring Lambda handler."""

from datetime import datetime, timezone
import json
import logging
import os
from typing import Any, Optional

from src.models.scoring import SessionType
from src.services.dynamodb_repository import DynamoDBRepository
from src.services.scoring_engine import ScoringEngine
from src.services.window_config import DEFAULT_PRACTICE_WINDOWS
from src.services.window_scoring import score_ground_window
from src.utils.geo import parse_utc_timestamp

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def ingest_and_score(
    reference_time: Optional[datetime] = None,
    repository: Optional[DynamoDBRepository] = None,
    engine: Optional[ScoringEngine] = None,
    include_windows: bool = False,
    practice_date: Optional[str] = None,
    allow_simulated_windows: bool = True,
    use_providers: bool = False,
) -> dict[str, Any]:
    """Read grounds and snapshots, score all session types, and persist recommendations."""
    repo = repository or DynamoDBRepository()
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

    grounds = repo.list_grounds()
    if not grounds:
        logger.info("No grounds found in GroundsTable; skipping scoring run.")
        return {
            "processed_grounds": 0,
            "recommendations_written": 0,
            "generated_at": ref_time.isoformat().replace("+00:00", "Z"),
            "message": "No grounds found",
        }

    # Optional real-provider ingestion (Open-Meteo/CAMS forecasts, CPCB OGD
    # observations). Disabled by default so scheduled runs without provider
    # configuration keep their existing behaviour; failures are isolated and
    # reported, never fatal to scoring.
    forecast_inputs: dict[tuple[str, str], Any] = {}
    # (practice_date, forecast_map) pairs to score. Provider ingestion may
    # cover multiple practice dates (e.g. today + tomorrow); each persisted
    # forecast vintage is scored for its own date so future-day windows get
    # real MODEL_FORECAST recommendations, not just today's.
    window_specs: list[tuple[Optional[str], dict[tuple[str, str], Any]]] = []
    ingestion_summary: Optional[dict[str, Any]] = None
    if use_providers:
        from src.services.ingestion import run_provider_ingestion
        from src.services.registry import PILOT_STATIONS

        ingestion = run_provider_ingestion(
            repository=repo,
            grounds=grounds,
            reference_time=ref_time,
            practice_dates=[practice_date] if practice_date else None,
            registry_stations=PILOT_STATIONS,
        )
        forecast_inputs = ingestion.forecast_inputs
        for forecast_date, fmap in ingestion.forecast_inputs_by_date.items():
            window_specs.append((forecast_date, fmap))
        ingestion_summary = {
            "observations_fetched": ingestion.observations_fetched,
            "observations_written": ingestion.observations_written,
            "observations_skipped": ingestion.observations_skipped,
            "forecasts_written": ingestion.forecasts_written,
            "errors": ingestion.errors,
        }
    if not window_specs and (include_windows or forecast_inputs):
        window_specs.append((practice_date, forecast_inputs))

    recommendations_written = 0
    for ground in grounds:
        snapshots = repo.get_snapshots_for_ground(ground.ground_id)
        for session_type in SessionType:
            result = scoring_engine.score_ground(
                ground=ground,
                stations=snapshots,
                session_type=session_type,
                reference_time=ref_time,
            )
            repo.save_recommendation(result)
            recommendations_written += 1

            for spec_date, spec_forecasts in window_specs:
                for window in DEFAULT_PRACTICE_WINDOWS.values():
                    window_result = score_ground_window(
                        ground=ground,
                        session_type=session_type,
                        window=window,
                        practice_date=spec_date,
                        forecast_input=spec_forecasts.get(
                            (ground.ground_id, window.window_id)
                        ),
                        allow_simulated=allow_simulated_windows,
                        engine=scoring_engine,
                        reference_time=ref_time,
                    )
                    repo.save_recommendation(window_result)
                    recommendations_written += 1

    response: dict[str, Any] = {
        "processed_grounds": len(grounds),
        "recommendations_written": recommendations_written,
        "generated_at": ref_time.isoformat().replace("+00:00", "Z"),
    }
    if ingestion_summary is not None:
        response["provider_ingestion"] = ingestion_summary
    return response


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Handle scheduled EventBridge trigger for air-quality ingestion and scoring."""
    raw_ref = event.get("reference_time") if isinstance(event, dict) else None
    ref_time = parse_utc_timestamp(raw_ref) if isinstance(raw_ref, str) else None
    include_windows = (
        bool(event.get("include_windows", False)) if isinstance(event, dict) else False
    )
    practice_date = (
        event.get("practice_date") if isinstance(event, dict) else None
    )
    use_providers_raw = (
        event.get("use_providers") if isinstance(event, dict) else None
    )
    if use_providers_raw is None:
        # Scheduled EventBridge invocations carry no body — provider
        # ingestion is controlled by PROVIDER_INGESTION_ENABLED. Default is
        # OFF so a missing configuration never silently enables external
        # calls; the deployed template sets it explicitly.
        use_providers = os.environ.get(
            "PROVIDER_INGESTION_ENABLED", ""
        ).strip().lower() in ("1", "true", "yes")
    else:
        use_providers = bool(use_providers_raw)

    try:
        summary = ingest_and_score(
            reference_time=ref_time,
            include_windows=include_windows,
            practice_date=practice_date,
            use_providers=use_providers,
        )
        return {
            "statusCode": 200,
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps(summary),
        }
    except Exception as exc:
        logger.exception("Failed during scheduled ingest_and_score run.")
        return {
            "statusCode": 500,
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps({"error": str(exc)}),
        }
