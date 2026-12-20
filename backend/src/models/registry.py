"""Registry domain models for verified cricket grounds and monitoring stations."""

from dataclasses import dataclass


@dataclass(frozen=True)
class MonitoringStation:
    """Master record for a physical air-quality monitoring station.

    Registry entries must only be created from verifiable public sources
    (e.g. CPCB CAAQM station lists, operator publications). Coordinates must
    never be invented; unverified locations are excluded from the registry.
    """

    station_id: str
    name: str
    latitude: float
    longitude: float
    city: str = ""
    provider: str = ""
    verification_source: str = ""
    is_active: bool = True
