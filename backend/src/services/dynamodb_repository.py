"""DynamoDB repository for Grounds, StationSnapshots, and GroundRecommendations."""

from decimal import Decimal
import os
from typing import Any, Optional

from src.models.scoring import (
    ConfidenceLevel,
    DataMode,
    EvidenceType,
    Ground,
    ScoringFlag,
    ScoringResult,
    SessionType,
    StationReading,
    Verdict,
    WeightedStation,
)
from src.services.window_scoring import ForecastWindowInput


def to_dynamodb_value(value: Any) -> Any:
    """Recursively convert Python floats into Decimal for DynamoDB storage."""
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: to_dynamodb_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_dynamodb_value(item) for item in value]
    return value


def from_dynamodb_value(value: Any) -> Any:
    """Recursively convert DynamoDB Decimal values back into float/int."""
    if isinstance(value, Decimal):
        if value == value.to_integral_value():
            return int(value)
        return float(value)
    if isinstance(value, dict):
        return {k: from_dynamodb_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [from_dynamodb_value(item) for item in value]
    return value


def _get_required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def _parse_evidence_type(value: Any) -> EvidenceType:
    """Parse a stored evidence_type, defaulting to OBSERVATION."""
    if value is None:
        return EvidenceType.OBSERVATION
    try:
        return EvidenceType(str(value))
    except ValueError:
        return EvidenceType.OBSERVATION


def _parse_is_active(value: Any) -> bool:
    """Parse an is_active flag, defaulting to True for legacy records."""
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip().lower() not in ("false", "0", "no", "inactive")
    return bool(value)


def _ground_from_item(item: dict[str, Any]) -> Ground:
    """Build a Ground domain model from a deserialized DynamoDB item."""
    return Ground(
        ground_id=str(item["ground_id"]),
        name=str(item.get("name", item["ground_id"])),
        latitude=float(item["latitude"]),
        longitude=float(item["longitude"]),
        city=str(item.get("city", "")),
        timezone=item.get("timezone"),
        ground_type=item.get("ground_type"),
        verification_source=item.get("verification_source"),
        is_active=_parse_is_active(item.get("is_active")),
    )


class DynamoDBRepository:
    """Data access layer wrapping the three CreaseClear DynamoDB tables."""

    def __init__(
        self,
        dynamodb_resource: Any = None,
        grounds_table_name: Optional[str] = None,
        snapshots_table_name: Optional[str] = None,
        recommendations_table_name: Optional[str] = None,
        forecasts_table_name: Optional[str] = None,
    ) -> None:
        if dynamodb_resource is None:
            import boto3

            dynamodb_resource = boto3.resource("dynamodb")

        self._grounds_table = dynamodb_resource.Table(
            grounds_table_name or _get_required_env("GROUNDS_TABLE")
        )
        self._snapshots_table = dynamodb_resource.Table(
            snapshots_table_name or _get_required_env("STATION_SNAPSHOTS_TABLE")
        )
        self._recommendations_table = dynamodb_resource.Table(
            recommendations_table_name
            or _get_required_env("GROUND_RECOMMENDATIONS_TABLE")
        )
        forecasts_name = forecasts_table_name or os.environ.get(
            "FORECAST_SNAPSHOTS_TABLE", ""
        ).strip()
        self._forecasts_table = (
            dynamodb_resource.Table(forecasts_name) if forecasts_name else None
        )

    def list_grounds(self) -> list[Ground]:
        """Scan GroundsTable and return all Ground domain models."""
        items: list[dict[str, Any]] = []
        response = self._grounds_table.scan()
        items.extend(response.get("Items", []))
        while "LastEvaluatedKey" in response:
            response = self._grounds_table.scan(
                ExclusiveStartKey=response["LastEvaluatedKey"]
            )
            items.extend(response.get("Items", []))

        grounds: list[Ground] = []
        for raw in items:
            item = from_dynamodb_value(raw)
            ground = _ground_from_item(item)
            if ground.is_active:
                grounds.append(ground)
        return grounds

    def get_ground(self, ground_id: str) -> Optional[Ground]:
        """Fetch a single ground by ground_id."""
        response = self._grounds_table.get_item(Key={"ground_id": ground_id})
        raw = response.get("Item")
        if not raw:
            return None
        item = from_dynamodb_value(raw)
        return _ground_from_item(item)

    def get_snapshots_for_ground(self, ground_id: str) -> list[StationReading]:
        """Query StationSnapshotsTable by ground_id using ground-observed-index."""
        from boto3.dynamodb.conditions import Key

        response = self._snapshots_table.query(
            IndexName="ground-observed-index",
            KeyConditionExpression=Key("ground_id").eq(ground_id),
        )
        items = response.get("Items", [])

        readings: list[StationReading] = []
        for raw in items:
            item = from_dynamodb_value(raw)
            lat = item.get("latitude")
            lon = item.get("longitude")
            aqi = item.get("aqi")
            readings.append(
                StationReading(
                    station_id=str(item["station_id"]),
                    latitude=float(lat) if lat is not None else None,
                    longitude=float(lon) if lon is not None else None,
                    aqi=float(aqi) if aqi is not None else None,
                    observed_at=item.get("observed_at"),
                    evidence_type=_parse_evidence_type(item.get("evidence_type")),
                )
            )
        return readings

    def save_recommendation(self, result: ScoringResult) -> dict[str, Any]:
        """Persist a ScoringResult with provenance into GroundRecommendationsTable."""
        payload = result.to_dict()
        recommendation_id = (
            result.recommendation_id
            or f"{result.ground_id}#{result.session_type.value}"
        )
        item = {
            **payload,
            "recommendation_id": recommendation_id,
            "freshest_age_hours": result.freshest_age_hours,
        }
        self._recommendations_table.put_item(Item=to_dynamodb_value(item))
        return item

    def get_recommendations_by_session(
        self, session_type: SessionType
    ) -> list[ScoringResult]:
        """Query GroundRecommendationsTable by session_type using session-generated-index."""
        from boto3.dynamodb.conditions import Key

        response = self._recommendations_table.query(
            IndexName="session-generated-index",
            KeyConditionExpression=Key("session_type").eq(session_type.value),
        )
        items = [from_dynamodb_value(raw) for raw in response.get("Items", [])]

        # Keep the latest record per (ground_id, session_type, practice_date, window_id).
        latest_by_key: dict[
            tuple[str, str, Optional[str], Optional[str]], dict[str, Any]
        ] = {}
        for item in items:
            dedupe_key = (
                str(item["ground_id"]),
                str(item["session_type"]),
                item.get("practice_date"),
                item.get("window_id"),
            )
            prev = latest_by_key.get(dedupe_key)
            if prev is None or str(item.get("generated_at", "")) > str(
                prev.get("generated_at", "")
            ):
                latest_by_key[dedupe_key] = item

        results: list[ScoringResult] = []
        for item in latest_by_key.values():
            stations = tuple(
                WeightedStation(
                    station_id=str(st["station_id"]),
                    distance_km=float(st["distance_km"]),
                    age_hours=float(st["age_hours"]),
                    aqi=float(st["aqi"]),
                    raw_weight=float(st["raw_weight"]),
                    normalized_weight=float(st["normalized_weight"]),
                    evidence_type=_parse_evidence_type(st.get("evidence_type")),
                )
                for st in item.get("contributing_stations", [])
            )
            freshest_raw = item.get("freshest_age_hours")
            freshest_age = (
                float(freshest_raw)
                if freshest_raw is not None
                else (min(s.age_hours for s in stations) if stations else None)
            )
            raw_mode = item.get("data_mode")
            data_mode = DataMode(raw_mode) if raw_mode is not None else None
            results.append(
                ScoringResult(
                    ground_id=str(item["ground_id"]),
                    session_type=SessionType(item["session_type"]),
                    estimated_aqi=(
                        float(item["estimated_aqi"])
                        if item.get("estimated_aqi") is not None
                        else None
                    ),
                    effective_aqi=(
                        float(item["effective_aqi"])
                        if item.get("effective_aqi") is not None
                        else None
                    ),
                    confidence=ConfidenceLevel(item["confidence"]),
                    confidence_percentage=float(item["confidence_percentage"]),
                    verdict=Verdict(item["verdict"]),
                    flags=tuple(ScoringFlag(f) for f in item.get("flags", [])),
                    contributing_stations=stations,
                    generated_at=str(item["generated_at"]),
                    explanation=item.get("explanation"),
                    freshest_age_hours=freshest_age,
                    confidence_penalty=(
                        float(item["confidence_penalty"])
                        if item.get("confidence_penalty") is not None
                        else None
                    ),
                    recommendation_id=item.get("recommendation_id"),
                    window_id=item.get("window_id"),
                    window_start=item.get("window_start"),
                    window_end=item.get("window_end"),
                    practice_date=item.get("practice_date"),
                    timezone=item.get("timezone"),
                    data_mode=data_mode,
                    source_provider=item.get("source_provider"),
                    source_timestamp=item.get("source_timestamp"),
                    forecast_valid_from=item.get("forecast_valid_from"),
                    forecast_valid_until=item.get("forecast_valid_until"),
                    evidence_type=_parse_evidence_type(item.get("evidence_type")),
                    source_model=item.get("source_model"),
                    aqi_standard=item.get("aqi_standard"),
                )
            )
        return results

    def save_snapshot(
        self,
        ground_id: str,
        reading: StationReading,
        snapshot_id: Optional[str] = None,
        provider: Optional[str] = None,
        retrieved_at: Optional[str] = None,
    ) -> dict[str, Any]:
        """Persist a station observation snapshot (idempotent by snapshot_id).

        The default snapshot_id is deterministic —
        ``{station_id}#{ground_id}#{observed_at}`` — so re-ingesting the same
        observation overwrites rather than duplicates.
        """
        resolved_id = snapshot_id or (
            f"{reading.station_id}#{ground_id}#{reading.observed_at}"
        )
        item = {
            "snapshot_id": resolved_id,
            "ground_id": ground_id,
            "station_id": reading.station_id,
            "latitude": reading.latitude,
            "longitude": reading.longitude,
            "aqi": reading.aqi,
            "observed_at": reading.observed_at,
            "evidence_type": reading.evidence_type.value,
            "provider": provider,
            "retrieved_at": retrieved_at,
        }
        self._snapshots_table.put_item(Item=to_dynamodb_value(item))
        return item

    def _require_forecasts_table(self) -> Any:
        if self._forecasts_table is None:
            raise RuntimeError(
                "Forecast snapshots table is not configured "
                "(FORECAST_SNAPSHOTS_TABLE)."
            )
        return self._forecasts_table

    def save_forecast(
        self,
        ground_id: str,
        window_id: str,
        practice_date: str,
        forecast: "ForecastWindowInput",
    ) -> dict[str, Any]:
        """Persist a forecast vintage (idempotent by deterministic forecast_id).

        ``forecast_id`` embeds provider/model/ground/window/date/issue time so
        the same vintage can never be stored twice.
        """
        table = self._require_forecasts_table()
        vintage = forecast.vintage_at or "unknown-vintage"
        forecast_id = (
            f"{forecast.provider}#{forecast.model or 'nomodel'}#"
            f"{ground_id}#{window_id}#{practice_date}#{vintage}"
        )
        stations = [
            {
                "station_id": st.station_id,
                "latitude": st.latitude,
                "longitude": st.longitude,
                "aqi": st.aqi,
                "observed_at": st.observed_at,
                "evidence_type": st.evidence_type.value,
            }
            for st in forecast.stations
        ]
        item = {
            "forecast_id": forecast_id,
            "ground_id": ground_id,
            "window_id": window_id,
            "practice_date": practice_date,
            "provider": forecast.provider,
            "model": forecast.model,
            "aqi_standard": forecast.aqi_standard,
            "issued_at": forecast.issued_at,
            "retrieved_at": forecast.retrieved_at,
            "forecast_generated_at": forecast.forecast_generated_at,
            "valid_from": forecast.valid_from,
            "valid_until": forecast.valid_until,
            "is_cached": forecast.is_cached,
            "max_issue_age_hours": forecast.max_issue_age_hours,
            "stations": stations,
        }
        table.put_item(Item=to_dynamodb_value(item))
        return item

    def get_latest_forecasts(
        self, ground_id: str, practice_date: str
    ) -> dict[str, ForecastWindowInput]:
        """Return the freshest persisted forecast per window for a ground/date."""
        from boto3.dynamodb.conditions import Key

        table = self._require_forecasts_table()
        response = table.query(
            IndexName="ground-window-index",
            KeyConditionExpression=Key("ground_id").eq(ground_id),
        )
        items = [from_dynamodb_value(raw) for raw in response.get("Items", [])]

        latest: dict[str, tuple[str, dict[str, Any]]] = {}
        for item in items:
            if item.get("practice_date") != practice_date:
                continue
            window_id = str(item.get("window_id", ""))
            issued = str(
                item.get("issued_at")
                or item.get("retrieved_at")
                or item.get("forecast_id", "")
            )
            prev = latest.get(window_id)
            if prev is None or issued > prev[0]:
                latest[window_id] = (issued, item)

        forecasts: dict[str, ForecastWindowInput] = {}
        for window_id, (_, item) in latest.items():
            stations = tuple(
                StationReading(
                    station_id=str(st["station_id"]),
                    latitude=st.get("latitude"),
                    longitude=st.get("longitude"),
                    aqi=st.get("aqi"),
                    observed_at=st.get("observed_at"),
                    evidence_type=_parse_evidence_type(st.get("evidence_type")),
                )
                for st in item.get("stations", [])
            )
            forecasts[window_id] = ForecastWindowInput(
                stations=stations,
                provider=str(item.get("provider", "")),
                forecast_generated_at=item.get("forecast_generated_at"),
                is_cached=bool(item.get("is_cached", False)),
                issued_at=item.get("issued_at"),
                retrieved_at=item.get("retrieved_at"),
                valid_from=item.get("valid_from"),
                valid_until=item.get("valid_until"),
                model=item.get("model"),
                aqi_standard=item.get("aqi_standard"),
                max_issue_age_hours=(
                    float(item["max_issue_age_hours"])
                    if item.get("max_issue_age_hours") is not None
                    else None
                ),
            )
        return forecasts
