"""CPCB air-quality observation adapter via the data.gov.in OGD platform.

Data policy
-----------
- API credentials are NEVER hardcoded. Resolution order:
  1. ``DATA_GOV_IN_API_KEY`` environment variable.
  2. AWS Secrets Manager secret named by ``CPCB_API_KEY_SECRET_NAME``.
- The OGD resource returns one row per (station, pollutant, hour) with
  ``pollutant_id``/``avg_value`` — it is NOT a per-station AQI feed. Rows are
  grouped per station; an ``aqi`` value is only populated when the resource
  actually reports an AQI pollutant row. Pollutant-only stations yield
  ``aqi=None`` and are skipped by scoring rather than fabricated.
- ``last_update`` is parsed as IST (Asia/Kolkata) and converted to UTC.
  Future-dated or unparseable timestamps are rejected.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import os
import re
from typing import Any, Callable, Optional
import urllib.parse
import urllib.request

from src.models.scoring import EvidenceType
from src.utils.geo import is_valid_coordinates, parse_utc_timestamp

DATA_GOV_IN_RESOURCE_ID = "3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69"
DATA_GOV_IN_BASE_URL = f"https://api.data.gov.in/resource/{DATA_GOV_IN_RESOURCE_ID}"
CPCB_PROVIDER = "CPCB (data.gov.in OGD)"
IST = timezone(timedelta(hours=5, minutes=30))
# Allow small clock skew when rejecting future-dated observations.
FUTURE_SKEW_MINUTES = 30


@dataclass(frozen=True)
class CpcbStationObservation:
    """A single station's latest pollutant/AQI reading from the OGD feed."""

    station_key: str
    station_name: str
    city: str
    state: str
    station_id: str
    latitude: float
    longitude: float
    aqi: Optional[float]
    pollutants: dict[str, float]
    observed_at: str
    evidence_type: EvidenceType = EvidenceType.OBSERVATION


def resolve_api_key(
    env: Optional[dict[str, str]] = None,
    secret_loader: Optional[Callable[[str], str]] = None,
) -> Optional[str]:
    """Resolve the data.gov.in API key from env or Secrets Manager."""
    environ = env if env is not None else dict(os.environ)
    key = environ.get("DATA_GOV_IN_API_KEY", "").strip()
    if key:
        return key
    secret_name = environ.get("CPCB_API_KEY_SECRET_NAME", "").strip()
    if not secret_name:
        return None
    loader = secret_loader or _load_secret_string
    try:
        return loader(secret_name).strip() or None
    except Exception:
        return None


def _load_secret_string(secret_name: str) -> str:
    import boto3

    client = boto3.client("secretsmanager")
    response = client.get_secret_value(SecretId=secret_name)
    return str(response.get("SecretString", ""))


def _default_http_get(url: str, timeout: float) -> dict[str, Any]:
    request = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": "CreaseClear/0.1"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:48] or "unknown"


def _parse_last_update(raw: Any) -> Optional[datetime]:
    """Parse 'DD-MM-YYYY HH:MM:SS' (IST) into an aware UTC datetime."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    cleaned = raw.strip()
    for fmt in ("%d-%m-%Y %H:%M:%S", "%d/%m/%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.strptime(cleaned, fmt)
            return dt.replace(tzinfo=IST).astimezone(timezone.utc)
        except ValueError:
            continue
    iso = parse_utc_timestamp(cleaned)
    return iso


def _station_slug(station_name: str, city: str) -> str:
    base = station_name.split("-")[0].strip() or station_name
    return _slugify(f"{city}-{base}")


def fetch_station_observations(
    api_key: Optional[str] = None,
    state: Optional[str] = None,
    limit: int = 1000,
    http_get: Optional[Callable[[str, float], dict[str, Any]]] = None,
    timeout: float = 20.0,
    reference_time: Optional[datetime] = None,
) -> list[CpcbStationObservation]:
    """Fetch and group the latest CPCB OGD pollutant readings by station.

    Returns only observations with valid coordinates, a parseable
    non-future ``last_update`` and at least one pollutant value. ``aqi`` is
    populated only when the feed reports an AQI row — never estimated here.
    """
    key = api_key if api_key is not None else resolve_api_key()
    if not key:
        raise RuntimeError(
            "No data.gov.in API key configured. Set DATA_GOV_IN_API_KEY or "
            "CPCB_API_KEY_SECRET_NAME (AWS Secrets Manager)."
        )

    params = {
        "api-key": key,
        "format": "json",
        "limit": str(limit),
    }
    if state:
        params["filters[state]"] = state
    url = f"{DATA_GOV_IN_BASE_URL}?{urllib.parse.urlencode(params)}"
    fetch = http_get or _default_http_get
    payload = fetch(url, timeout)

    records = payload.get("records") if isinstance(payload, dict) else None
    if not isinstance(records, list):
        raise ValueError("data.gov.in response missing 'records' list.")

    ref_utc = (
        reference_time.astimezone(timezone.utc)
        if reference_time is not None and reference_time.tzinfo is not None
        else (
            reference_time.replace(tzinfo=timezone.utc)
            if reference_time is not None
            else datetime.now(timezone.utc)
        )
    )

    # Group rows by (station identity, last_update); keep the latest vintage.
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    for row in records:
        if not isinstance(row, dict):
            continue
        station_name = str(row.get("station", "")).strip()
        city = str(row.get("city", "")).strip()
        state_name = str(row.get("state", "")).strip()
        last_update = str(row.get("last_update", "")).strip()
        if not station_name or not last_update:
            continue
        group_key = (station_name.lower(), last_update)
        entry = grouped.setdefault(
            group_key,
            {
                "station_name": station_name,
                "city": city,
                "state": state_name,
                "last_update": last_update,
                "latitude": row.get("latitude"),
                "longitude": row.get("longitude"),
                "pollutants": {},
            },
        )
        pollutant_id = str(row.get("pollutant_id", "")).strip()
        avg_raw = row.get("avg_value", row.get("value"))
        try:
            value = float(avg_raw)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            continue
        if pollutant_id:
            entry["pollutants"][pollutant_id] = value

    observations: list[CpcbStationObservation] = []
    for entry in grouped.values():
        try:
            lat = float(entry["latitude"])
            lon = float(entry["longitude"])
        except (TypeError, ValueError):
            continue
        if not is_valid_coordinates(lat, lon):
            continue
        observed_dt = _parse_last_update(entry["last_update"])
        if observed_dt is None:
            continue
        if observed_dt > ref_utc + timedelta(minutes=FUTURE_SKEW_MINUTES):
            continue
        pollutants = entry["pollutants"]
        if not pollutants:
            continue
        aqi_raw = pollutants.get("AQI") or pollutants.get("aqi")
        observations.append(
            CpcbStationObservation(
                station_key=f"{entry['station_name'].lower()}|{entry['last_update']}",
                station_name=entry["station_name"],
                city=entry["city"],
                state=entry["state"],
                station_id=f"st-cpcb-{_station_slug(entry['station_name'], entry['city'])}",
                latitude=lat,
                longitude=lon,
                aqi=float(aqi_raw) if aqi_raw is not None else None,
                pollutants=pollutants,
                observed_at=observed_dt.isoformat().replace("+00:00", "Z"),
            )
        )
    return observations
