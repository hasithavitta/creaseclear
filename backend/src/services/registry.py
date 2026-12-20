"""Verified pilot registry of cricket grounds and air-quality monitoring stations.

Data policy
-----------
- Every entry carries a ``verification_source`` citing where the coordinates
  and identity were verified. Entries without a reliable public source are
  excluded rather than approximated.
- Station-to-ground association is computed purely from great-circle distance
  (``haversine_km``). City names are descriptive metadata only and are never
  used for matching.
- ``is_active=False`` entries are retained for auditability but excluded from
  matching and scoring inputs.
"""

from dataclasses import dataclass
from typing import Optional, Sequence

from src.models.registry import MonitoringStation
from src.models.scoring import Ground
from src.utils.geo import haversine_km, is_valid_coordinates

# Conservative pilot matching radius. The scoring engine's disagreement
# detection already uses 25 km; matching beyond that adds noise, not signal.
DEFAULT_MAX_MATCH_DISTANCE_KM = 25.0

PILOT_GROUNDS: tuple[Ground, ...] = (
    Ground(
        ground_id="g-wankhede",
        name="Wankhede Stadium",
        latitude=18.9389,
        longitude=72.8258,
        city="Mumbai",
        timezone="Asia/Kolkata",
        ground_type="STADIUM",
        verification_source=(
            "Existing CreaseClear ground registry; cross-checked against "
            "public stadium references (Wikipedia/Wikidata)."
        ),
    ),
    Ground(
        ground_id="g-chinnaswamy",
        name="M. Chinnaswamy Stadium",
        latitude=12.9788,
        longitude=77.5996,
        city="Bengaluru",
        timezone="Asia/Kolkata",
        ground_type="STADIUM",
        verification_source=(
            "Existing CreaseClear ground registry; cross-checked against "
            "public stadium references (Wikipedia/Wikidata)."
        ),
    ),
    Ground(
        ground_id="g-mca-pune",
        name="Maharashtra Cricket Association Stadium",
        latitude=18.6744,
        longitude=73.7067,
        city="Pune",
        timezone="Asia/Kolkata",
        ground_type="STADIUM",
        verification_source=(
            "Wikipedia 'Maharashtra Cricket Association Stadium' "
            "(18°40'28\"N 73°42'24\"E); corroborated by Wikidata Q7631918 "
            "and OpenStreetMap."
        ),
    ),
    Ground(
        ground_id="g-green-park-kanpur",
        name="Green Park Stadium",
        latitude=26.4819,
        longitude=80.3478,
        city="Kanpur",
        timezone="Asia/Kolkata",
        ground_type="STADIUM",
        verification_source=(
            "Wikipedia 'Green Park Stadium' (26°28'55\"N 80°20'52\"E); "
            "corroborated by Wikidata Q5602959 and OpenStreetMap."
        ),
    ),
    Ground(
        ground_id="g-aca-vdca-vizag",
        name="ACA–VDCA Cricket Stadium",
        latitude=17.7975,
        longitude=83.3523,
        city="Visakhapatnam",
        timezone="Asia/Kolkata",
        ground_type="STADIUM",
        verification_source=(
            "Wikipedia 'ACA–VDCA Cricket Stadium' (17°47'49\"N 83°21'07\"E); "
            "corroborated by OpenStreetMap and TheSportsDB venue record."
        ),
    ),
    Ground(
        ground_id="g-chemplast-iitm",
        name="Chemplast Cricket Ground (IIT Madras)",
        latitude=12.9882,
        longitude=80.2264,
        city="Chennai",
        timezone="Asia/Kolkata",
        ground_type="UNIVERSITY",
        verification_source=(
            "Chemplast Cricket Ground on the IIT Madras campus; coordinates "
            "per public gazetteer entry (12°59'17.66\"N 80°13'35.08\"E)."
        ),
    ),
)

PILOT_STATIONS: tuple[MonitoringStation, ...] = (
    MonitoringStation(
        station_id="st-cpcb-mumbai-colaba",
        name="Colaba, Mumbai",
        latitude=18.9100,
        longitude=72.8200,
        city="Mumbai",
        provider="CPCB",
        verification_source=(
            "CPCB CAAQM station list (ccr_docs/caaqms_list_All_India.pdf), "
            "operated by MPCB."
        ),
    ),
    MonitoringStation(
        station_id="st-cpcb-mumbai-navy-nagar",
        name="Navy Nagar-Colaba, Mumbai",
        latitude=18.897756,
        longitude=72.81332,
        city="Mumbai",
        provider="CPCB",
        verification_source=(
            "CPCB/IMD CAAQMS listing via SAFAR-Mumbai observational network "
            "and published station coordinate tables."
        ),
    ),
    MonitoringStation(
        station_id="st-cpcb-mumbai-worli",
        name="Worli, Mumbai",
        latitude=18.9936162,
        longitude=72.8128113,
        city="Mumbai",
        provider="CPCB",
        verification_source=(
            "CPCB CAAQM station 'Worli, Mumbai - MPCB' (NEERI Building, "
            "Dr. Annie Besant Road); coordinates per published station "
            "directory."
        ),
    ),
    MonitoringStation(
        station_id="st-cpcb-mumbai-bkc",
        name="Bandra Kurla Complex, Mumbai",
        latitude=19.0535,
        longitude=72.8464,
        city="Mumbai",
        provider="CPCB",
        verification_source=(
            "CPCB CAAQM station list, 'Bandra Kurla Complex, Mumbai - IITM' "
            "(#5392)."
        ),
    ),
    MonitoringStation(
        station_id="st-cpcb-bengaluru-city-railway",
        name="City Railway Station, Bengaluru",
        latitude=12.977387,
        longitude=77.570555,
        city="Bengaluru",
        provider="CPCB",
        verification_source=(
            "KSPCB CAAQMS status table reproduced in CPCB reply to "
            "NGT OA No. 15/2025 (operational, commercial/residential)."
        ),
    ),
    MonitoringStation(
        station_id="st-cpcb-bengaluru-btm-layout",
        name="BTM Layout, Bengaluru",
        latitude=12.9135218,
        longitude=77.5950804,
        city="Bengaluru",
        provider="CPCB",
        verification_source=(
            "CPCB CAAQM station list, 'BTM Layout, Bengaluru - CPCB' "
            "(#162); coordinates per NGT OA No. 15/2025 CPCB reply table."
        ),
    ),
    MonitoringStation(
        station_id="st-cpcb-pune-transport-nagar",
        name="Transport Nagar-Nigdi, Pune",
        latitude=18.6643,
        longitude=73.7640,
        city="Pune",
        provider="CPCB",
        verification_source=(
            "CPCB CAAQM station list, 'Transport Nagar-Nigdi, Pune - IITM' "
            "(#5408)."
        ),
    ),
)


@dataclass(frozen=True)
class StationMatch:
    """A monitoring station matched to a ground by physical distance."""

    station: MonitoringStation
    distance_km: float


def is_valid_ground(ground: Ground) -> bool:
    """Return True when a ground has a usable identity and coordinates."""
    return (
        bool(ground.ground_id)
        and bool(ground.name)
        and is_valid_coordinates(ground.latitude, ground.longitude)
    )


def is_valid_station(station: MonitoringStation) -> bool:
    """Return True when a station has a usable identity and coordinates."""
    return (
        bool(station.station_id)
        and bool(station.name)
        and is_valid_coordinates(station.latitude, station.longitude)
    )


def validate_registry(
    grounds: Sequence[Ground] = PILOT_GROUNDS,
    stations: Sequence[MonitoringStation] = PILOT_STATIONS,
) -> list[str]:
    """Return a list of registry integrity problems (empty means valid)."""
    issues: list[str] = []

    def _check_duplicates(entries: Sequence[object], id_attr: str, label: str) -> None:
        seen: set[str] = set()
        for entry in entries:
            entry_id = str(getattr(entry, id_attr))
            if entry_id in seen:
                issues.append(f"Duplicate {label} id: {entry_id}")
            seen.add(entry_id)

    _check_duplicates(grounds, "ground_id", "ground")
    _check_duplicates(stations, "station_id", "station")

    for ground in grounds:
        if not is_valid_ground(ground):
            issues.append(f"Invalid ground record: {ground.ground_id!r}")
        if not ground.verification_source:
            issues.append(f"Ground missing verification_source: {ground.ground_id}")

    for station in stations:
        if not is_valid_station(station):
            issues.append(f"Invalid station record: {station.station_id!r}")
        if not station.verification_source:
            issues.append(
                f"Station missing verification_source: {station.station_id}"
            )

    return issues


def stations_for_ground(
    ground: Ground,
    stations: Optional[Sequence[MonitoringStation]] = None,
    max_distance_km: float = DEFAULT_MAX_MATCH_DISTANCE_KM,
) -> list[StationMatch]:
    """Return active, valid stations within ``max_distance_km`` of a ground.

    Matching is based solely on great-circle distance between verified
    coordinates — never on city names or other metadata. Results are sorted
    by ascending distance with ``station_id`` as a deterministic tie-break.
    """
    if not is_valid_ground(ground):
        return []

    candidates = PILOT_STATIONS if stations is None else stations
    matches: list[StationMatch] = []
    for station in candidates:
        if not station.is_active or not is_valid_station(station):
            continue
        distance = haversine_km(
            ground.latitude,
            ground.longitude,
            station.latitude,
            station.longitude,
        )
        if distance <= max_distance_km:
            matches.append(StationMatch(station=station, distance_km=distance))

    matches.sort(key=lambda m: (m.distance_km, m.station.station_id))
    return matches
