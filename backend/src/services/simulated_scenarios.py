"""Deterministic demonstration scenario generator for practice windows.

Isolated from real StationSnapshots ingestion. Produces reproducible
SIMULATED station inputs when no live forecast provider is configured.
"""

from datetime import datetime, timedelta, timezone
import hashlib

from src.models.scoring import EvidenceType, Ground, StationReading

SIMULATED_PROVIDER_NAME = "creaseclear-demo-scenario"

_WINDOW_BASE_AQI: dict[str, float] = {
    "EARLY_MORNING": 68.0,
    "MORNING": 102.0,
    "EVENING": 148.0,
}


def _deterministic_offset(seed_text: str, span: int) -> float:
    digest = hashlib.sha256(seed_text.encode("utf-8")).hexdigest()
    return float(int(digest[:8], 16) % span)


def get_simulated_window_stations(
    ground: Ground,
    window_id: str,
    practice_date: str,
    reference_time: datetime,
) -> tuple[StationReading, ...]:
    """Generate reproducible simulated station readings for demonstration.

    These values are synthetic scenarios for comparing grounds and windows
    and do not represent real environmental measurements.
    """
    ref_utc = (
        reference_time.astimezone(timezone.utc)
        if reference_time.tzinfo is not None
        else reference_time.replace(tzinfo=timezone.utc)
    )
    base_aqi = _WINDOW_BASE_AQI.get(window_id.upper(), 100.0)
    ground_offset = _deterministic_offset(
        f"{ground.ground_id}:{practice_date}:{window_id}", span=32
    )
    aqi_primary = base_aqi + ground_offset
    aqi_secondary = max(20.0, aqi_primary + 8.0)

    observed_primary = (ref_utc - timedelta(minutes=15)).isoformat().replace(
        "+00:00", "Z"
    )
    observed_secondary = (ref_utc - timedelta(minutes=25)).isoformat().replace(
        "+00:00", "Z"
    )

    return (
        StationReading(
            station_id=f"sim-{ground.ground_id}-1",
            latitude=ground.latitude + 0.005,
            longitude=ground.longitude + 0.005,
            aqi=aqi_primary,
            observed_at=observed_primary,
            evidence_type=EvidenceType.SIMULATED,
        ),
        StationReading(
            station_id=f"sim-{ground.ground_id}-2",
            latitude=ground.latitude - 0.010,
            longitude=ground.longitude + 0.008,
            aqi=aqi_secondary,
            observed_at=observed_secondary,
            evidence_type=EvidenceType.SIMULATED,
        ),
    )
