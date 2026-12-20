"""Provider ingestion orchestration for CreaseClear.

Invokes observation and forecast provider adapters independently, persists
evidence with distinct provenance, matches stations to grounds by verified
coordinates, and produces ForecastWindowInput objects for scoring.

Design rules
------------
- Each provider runs in isolation: a failure in one never blocks the other
  and never crashes the scoring pipeline — errors are collected in the
  summary.
- Observation snapshots use deterministic snapshot_ids
  (``station#ground#observed_at``); forecast vintages use deterministic
  forecast_ids — re-ingestion overwrites rather than duplicates.
- Nothing here fabricates data: adapters return what providers actually
  report, and unparseable/missing values are skipped, not estimated.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import logging
from typing import Any, Callable, Optional, Sequence

from src.models.registry import MonitoringStation
from src.models.scoring import Ground, StationReading
from src.services.dynamodb_repository import DynamoDBRepository
from src.services.providers import cpcb_ogd, open_meteo
from src.services.providers.cpcb_ogd import CpcbStationObservation
from src.services.window_config import (
    DEFAULT_GROUND_TIMEZONE,
    DEFAULT_PRACTICE_WINDOWS,
    resolve_practice_date,
)
from src.services.window_scoring import ForecastWindowInput
from src.utils.geo import haversine_km, is_valid_coordinates, parse_utc_timestamp

logger = logging.getLogger(__name__)

# Stations farther than this from a ground never contribute observations.
OBSERVATION_MATCH_RADIUS_KM = 25.0


@dataclass
class IngestionSummary:
    """Outcome of a provider ingestion run."""

    observations_fetched: int = 0
    observations_written: int = 0
    observations_skipped: int = 0
    forecasts_written: int = 0
    forecast_inputs: dict[tuple[str, str], ForecastWindowInput] = field(
        default_factory=dict
    )
    forecast_inputs_by_date: dict[str, dict[tuple[str, str], ForecastWindowInput]] = field(
        default_factory=dict
    )
    errors: list[str] = field(default_factory=list)


def _default_practice_dates(
    reference_time: datetime, count: int = 2
) -> list[str]:
    """Today and tomorrow in the default ground timezone (YYYY-MM-DD)."""
    from zoneinfo import ZoneInfo

    tz = ZoneInfo(DEFAULT_GROUND_TIMEZONE)
    today = reference_time.astimezone(tz).date()
    return [(today + timedelta(days=i)).isoformat() for i in range(count)]


def _station_id_for_observation(
    obs: CpcbStationObservation,
    registry_stations: Sequence[MonitoringStation],
) -> str:
    """Resolve a stable station_id, preferring verified registry entries."""
    obs_base = obs.station_name.split("-")[0].strip().lower()
    for station in registry_stations:
        reg_base = station.name.split("-")[0].strip().lower()
        if obs_base and (obs_base in reg_base or reg_base in obs_base):
            return station.station_id
    return obs.station_id


def ingest_observations(
    repository: DynamoDBRepository,
    grounds: Sequence[Ground],
    observations: Sequence[CpcbStationObservation],
    registry_stations: Sequence[MonitoringStation] = (),
    retrieved_at: Optional[str] = None,
) -> tuple[int, int, int]:
    """Persist observation snapshots matched to grounds by distance.

    Returns (written, skipped, matched_pairs). A station observation is
    written once per ground within OBSERVATION_MATCH_RADIUS_KM using a
    deterministic snapshot_id, so repeat ingestion is idempotent.
    """
    active_grounds = [g for g in grounds if g.is_active]
    written = 0
    skipped = 0
    pairs = 0
    for obs in observations:
        if obs.aqi is None:
            skipped += 1
            continue
        if not is_valid_coordinates(obs.latitude, obs.longitude):
            skipped += 1
            continue
        station_id = _station_id_for_observation(obs, registry_stations)
        reading = StationReading(
            station_id=station_id,
            latitude=obs.latitude,
            longitude=obs.longitude,
            aqi=obs.aqi,
            observed_at=obs.observed_at,
            evidence_type=obs.evidence_type,
        )
        for ground in active_grounds:
            distance = haversine_km(
                obs.latitude, obs.longitude, ground.latitude, ground.longitude
            )
            if distance > OBSERVATION_MATCH_RADIUS_KM:
                continue
            pairs += 1
            repository.save_snapshot(
                ground_id=ground.ground_id,
                reading=reading,
                provider=cpcb_ogd.CPCB_PROVIDER,
                retrieved_at=retrieved_at,
            )
            written += 1
    return written, skipped, pairs


def ingest_forecasts(
    repository: DynamoDBRepository,
    grounds: Sequence[Ground],
    practice_dates: Sequence[str],
    forecast_fetcher: Optional[Callable[[Ground], dict[str, Any]]] = None,
    reference_time: Optional[datetime] = None,
) -> tuple[int, dict[str, dict[tuple[str, str], ForecastWindowInput]], list[str]]:
    """Fetch, persist and package model forecasts per ground/window/date.

    ``forecast_fetcher`` defaults to the Open-Meteo adapter; injectable for
    tests. Returns (forecasts_written, inputs_by_date, errors).
    """
    fetcher = forecast_fetcher or (
        lambda ground: open_meteo.fetch_air_quality_forecast(
            ground.latitude, ground.longitude
        )
    )
    ref_time = reference_time or datetime.now(timezone.utc)
    written = 0
    inputs_by_date: dict[str, dict[tuple[str, str], ForecastWindowInput]] = {
        d: {} for d in practice_dates
    }
    errors: list[str] = []

    for ground in grounds:
        if not ground.is_active:
            continue
        try:
            payload = fetcher(ground)
        except Exception as exc:  # provider failure must not stop ingestion
            errors.append(f"{ground.ground_id}: forecast fetch failed: {exc}")
            logger.warning("Forecast fetch failed for %s: %s", ground.ground_id, exc)
            continue
        try:
            built = open_meteo.build_window_forecast_inputs(
                ground=ground,
                payload=payload,
                retrieved_at=ref_time,
                practice_dates=practice_dates,
            )
        except Exception as exc:
            errors.append(f"{ground.ground_id}: forecast parse failed: {exc}")
            logger.warning("Forecast parse failed for %s: %s", ground.ground_id, exc)
            continue
        for (gid, window_id, practice_date), forecast_input in built.items():
            try:
                repository.save_forecast(
                    ground_id=gid,
                    window_id=window_id,
                    practice_date=practice_date,
                    forecast=forecast_input,
                )
                written += 1
            except Exception as exc:
                errors.append(
                    f"{gid}/{window_id}/{practice_date}: persist failed: {exc}"
                )
                continue
            inputs_by_date.setdefault(practice_date, {})[(gid, window_id)] = (
                forecast_input
            )
    return written, inputs_by_date, errors


def run_provider_ingestion(
    repository: DynamoDBRepository,
    grounds: Sequence[Ground],
    reference_time: Optional[datetime] = None,
    practice_dates: Optional[Sequence[str]] = None,
    observation_fetcher: Optional[Callable[[], list[CpcbStationObservation]]] = None,
    forecast_fetcher: Optional[Callable[[Ground], dict[str, Any]]] = None,
    registry_stations: Sequence[MonitoringStation] = (),
) -> IngestionSummary:
    """Run observation + forecast ingestion independently.

    Provider adapters are injected for tests; defaults hit the real
    Open-Meteo API and the CPCB OGD feed (the latter only when an API key is
    configured — its absence is reported, never silently mocked).
    """
    ref_time = (
        reference_time.astimezone(timezone.utc)
        if reference_time is not None and reference_time.tzinfo is not None
        else (
            reference_time.replace(tzinfo=timezone.utc)
            if reference_time is not None
            else datetime.now(timezone.utc)
        )
    )
    dates = list(practice_dates) if practice_dates else _default_practice_dates(ref_time)
    summary = IngestionSummary()
    retrieved_iso = ref_time.isoformat().replace("+00:00", "Z")

    # --- Observations (CPCB OGD) ---
    try:
        fetch_obs = observation_fetcher or (
            lambda: cpcb_ogd.fetch_station_observations(reference_time=ref_time)
        )
        observations = fetch_obs()
        summary.observations_fetched = len(observations)
        written, skipped, _pairs = ingest_observations(
            repository=repository,
            grounds=grounds,
            observations=observations,
            registry_stations=registry_stations,
            retrieved_at=retrieved_iso,
        )
        summary.observations_written = written
        summary.observations_skipped = skipped
    except Exception as exc:
        summary.errors.append(f"observation ingestion failed: {exc}")
        logger.warning("Observation ingestion failed: %s", exc)

    # --- Forecasts (Open-Meteo/CAMS) ---
    written_f, inputs_by_date, forecast_errors = ingest_forecasts(
        repository=repository,
        grounds=grounds,
        practice_dates=dates,
        forecast_fetcher=forecast_fetcher,
        reference_time=ref_time,
    )
    summary.forecasts_written = written_f
    summary.forecast_inputs_by_date = inputs_by_date
    # Flatten for the primary practice date (first date) for callers that
    # score a single date.
    if dates:
        summary.forecast_inputs = inputs_by_date.get(dates[0], {})
    summary.errors.extend(forecast_errors)
    return summary
