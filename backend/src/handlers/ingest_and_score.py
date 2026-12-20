"""Scheduled ingestion and scoring Lambda handler."""

from datetime import datetime, timezone
import json
import logging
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

            if include_windows:
                for window in DEFAULT_PRACTICE_WINDOWS.values():
                    window_result = score_ground_window(
                        ground=ground,
                        session_type=session_type,
                        window=window,
                        practice_date=practice_date,
                        allow_simulated=allow_simulated_windows,
                        engine=scoring_engine,
                        reference_time=ref_time,
                    )
                    repo.save_recommendation(window_result)
                    recommendations_written += 1

    return {
        "processed_grounds": len(grounds),
        "recommendations_written": recommendations_written,
        "generated_at": ref_time.isoformat().replace("+00:00", "Z"),
    }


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

    try:
        summary = ingest_and_score(
            reference_time=ref_time,
            include_windows=include_windows,
            practice_date=practice_date,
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
