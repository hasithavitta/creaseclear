"""Open-Meteo air-quality API adapter (CAMS-based model forecasts).

Data policy
-----------
- Open-Meteo's air-quality endpoint serves CAMS (Copernicus Atmosphere
  Monitoring Service) model output. Every forecast produced here is
  MODEL_FORECAST evidence — never a physical station observation.
- The API does not expose the CAMS model initialization time; ``issued_at``
  is set to the retrieval timestamp and ``retrieved_at`` preserves the same
  value explicitly. Model-specific issue-age limits are configured via
  ``OPEN_METEO_MAX_ISSUE_AGE_HOURS`` rather than the observation freshness
  cutoff.
- AQI values derived here are US EPA AQI computed from PM2.5 — NOT CPCB
  National AQI.
- Attribution: "Weather data by Open-Meteo.com; air quality data based on
  the Copernicus Atmosphere Monitoring Service (CAMS)."
"""

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from typing import Any, Callable, Optional, Sequence
import urllib.parse
import urllib.request

from src.models.scoring import EvidenceType, Ground, StationReading
from src.services.aqi import pm25_to_us_epa_aqi
from src.services.window_config import (
    DEFAULT_PRACTICE_WINDOWS,
    PracticeWindow,
    compute_window_bounds,
)
from src.services.window_scoring import ForecastWindowInput
from src.utils.geo import parse_utc_timestamp

OPEN_METEO_AIR_QUALITY_URL = (
    "https://air-quality-api.open-meteo.com/v1/air-quality"
)
OPEN_METEO_PROVIDER = "Open-Meteo"
OPEN_METEO_MODEL = "CAMS"
# RETRIEVAL-AGE policy: Open-Meteo does not expose the CAMS model
# initialization/issue time, so forecast vintage is measured from when WE
# retrieved the data. CAMS fields update roughly twice daily; 12h allows two
# retrieval cycles before a persisted forecast is too old to score. This is
# NOT a verified model-issue-time limit.
OPEN_METEO_MAX_ISSUE_AGE_HOURS = 12.0
# AQI standard produced by this adapter: US EPA AQI interpolated from hourly
# PM2.5. This is explicitly NOT the CPCB National AQI.
OPEN_METEO_AQI_STANDARD = "US_EPA_AQI_PM2.5"
OPEN_METEO_FORECAST_DAYS = 3
OPEN_METEO_ATTRIBUTION = (
    "Weather data by Open-Meteo.com; air quality based on CAMS "
    "(Copernicus Atmosphere Monitoring Service)."
)

_REQUIRED_HOURLY_VARIABLES = ("pm2_5", "pm10", "nitrogen_dioxide")


@dataclass(frozen=True)
class HourlyPollutantReading:
    """One hourly model-grid pollutant observation (forecast evidence)."""

    valid_at: datetime
    pm25_ugm3: Optional[float]
    pm10_ugm3: Optional[float]
    no2_ugm3: Optional[float]


def _default_http_get(url: str, timeout: float) -> dict[str, Any]:
    request = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": "CreaseClear/0.1"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def fetch_air_quality_forecast(
    latitude: float,
    longitude: float,
    forecast_days: int = OPEN_METEO_FORECAST_DAYS,
    http_get: Optional[Callable[[str, float], dict[str, Any]]] = None,
    timeout: float = 15.0,
) -> dict[str, Any]:
    """Fetch the Open-Meteo/CAMS hourly air-quality forecast for a point.

    Raises ValueError on malformed responses; network errors propagate.
    """
    params = {
        "latitude": f"{latitude:.6f}",
        "longitude": f"{longitude:.6f}",
        "hourly": ",".join(_REQUIRED_HOURLY_VARIABLES),
        "forecast_days": str(forecast_days),
        "timezone": "UTC",
    }
    url = f"{OPEN_METEO_AIR_QUALITY_URL}?{urllib.parse.urlencode(params)}"
    fetch = http_get or _default_http_get
    payload = fetch(url, timeout)
    if not isinstance(payload, dict):
        raise ValueError("Open-Meteo response is not a JSON object.")
    hourly = payload.get("hourly")
    if not isinstance(hourly, dict):
        raise ValueError("Open-Meteo response missing 'hourly' object.")
    times = hourly.get("time")
    if not isinstance(times, list) or not times:
        raise ValueError("Open-Meteo response missing hourly 'time' series.")
    for variable in _REQUIRED_HOURLY_VARIABLES:
        if variable not in hourly:
            raise ValueError(
                f"Open-Meteo response missing hourly variable '{variable}'."
            )
    return payload


def parse_hourly_series(
    payload: dict[str, Any],
) -> list[HourlyPollutantReading]:
    """Parse an Open-Meteo hourly payload into validated UTC readings."""
    hourly = payload["hourly"]
    times = hourly["time"]
    pm25 = hourly["pm2_5"]
    pm10 = hourly["pm10"]
    no2 = hourly["nitrogen_dioxide"]

    readings: list[HourlyPollutantReading] = []
    for index, raw_time in enumerate(times):
        dt = parse_utc_timestamp(str(raw_time))
        if dt is None:
            continue

        def _value(series: Any) -> Optional[float]:
            if index >= len(series):
                return None
            val = series[index]
            if val is None:
                return None
            try:
                number = float(val)
            except (TypeError, ValueError):
                return None
            return number if number >= 0 else None

        readings.append(
            HourlyPollutantReading(
                valid_at=dt,
                pm25_ugm3=_value(pm25),
                pm10_ugm3=_value(pm10),
                no2_ugm3=_value(no2),
            )
        )
    return readings


def window_mean_us_epa_aqi(
    readings: Sequence[HourlyPollutantReading],
    window_start: datetime,
    window_end: datetime,
) -> Optional[float]:
    """Mean US EPA AQI (from PM2.5) across hourly readings inside a window."""
    aqi_values: list[float] = []
    for reading in readings:
        if not (window_start <= reading.valid_at < window_end):
            continue
        if reading.pm25_ugm3 is None:
            continue
        try:
            aqi_values.append(pm25_to_us_epa_aqi(reading.pm25_ugm3))
        except ValueError:
            continue
    if not aqi_values:
        return None
    return sum(aqi_values) / len(aqi_values)


def build_window_forecast_inputs(
    ground: Ground,
    payload: dict[str, Any],
    retrieved_at: datetime,
    practice_dates: Sequence[str],
    windows: Optional[dict[str, PracticeWindow]] = None,
) -> dict[tuple[str, str, str], ForecastWindowInput]:
    """Build per-(ground, window, practice_date) ForecastWindowInput objects.

    Each window forecast contains a single MODEL_FORECAST grid-point reading
    equal to the mean US EPA AQI derived from hourly PM2.5 — explicitly not a
    station observation and not a CPCB AQI.
    """
    readings = parse_hourly_series(payload)
    active_windows = windows or DEFAULT_PRACTICE_WINDOWS
    grid_station_id = (
        f"open-meteo-cams-{ground.latitude:.4f},{ground.longitude:.4f}"
    )
    retrieved_iso = retrieved_at.astimezone(timezone.utc).isoformat().replace(
        "+00:00", "Z"
    )

    result: dict[tuple[str, str, str], ForecastWindowInput] = {}
    for practice_date in practice_dates:
        for window in active_windows.values():
            start_iso, end_iso = compute_window_bounds(
                practice_date, window, ground.timezone or "Asia/Kolkata"
            )
            start_dt = parse_utc_timestamp(start_iso)
            end_dt = parse_utc_timestamp(end_iso)
            if start_dt is None or end_dt is None:
                continue
            mean_aqi = window_mean_us_epa_aqi(readings, start_dt, end_dt)
            station = StationReading(
                station_id=grid_station_id,
                latitude=ground.latitude,
                longitude=ground.longitude,
                aqi=mean_aqi,
                observed_at=None,
                evidence_type=EvidenceType.MODEL_FORECAST,
            )
            result[(ground.ground_id, window.window_id, practice_date)] = (
                ForecastWindowInput(
                    stations=[station],
                    provider=OPEN_METEO_PROVIDER,
                    # Open-Meteo does not expose CAMS issue/init time, so
                    # issued_at stays None — retrieval time is preserved
                    # separately and is NEVER represented as model issue time.
                    forecast_generated_at=None,
                    is_cached=False,
                    issued_at=None,
                    retrieved_at=retrieved_iso,
                    valid_from=start_iso,
                    valid_until=end_iso,
                    model=OPEN_METEO_MODEL,
                    max_issue_age_hours=OPEN_METEO_MAX_ISSUE_AGE_HOURS,
                    aqi_standard=OPEN_METEO_AQI_STANDARD,
                )
            )
    return result
