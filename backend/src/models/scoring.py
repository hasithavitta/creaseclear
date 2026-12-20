"""Domain models and enumerations for the CreaseClear reliability scoring engine."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class SessionType(str, Enum):
    """Supported cricket training and match session intensities."""

    FULL_MATCH_SIM = "FULL_MATCH_SIM"
    HIGH_INTENSITY = "HIGH_INTENSITY"
    LIGHT_DRILLS = "LIGHT_DRILLS"


class ConfidenceLevel(str, Enum):
    """Qualitative confidence levels for a ground recommendation."""

    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class Verdict(str, Enum):
    """Operational recommendation verdicts."""

    GO = "GO"
    CAUTION = "CAUTION"
    HOLD = "HOLD"
    UNVERIFIED = "UNVERIFIED"


class ScoringFlag(str, Enum):
    """Diagnostic flags attached to a scoring result."""

    STALE_DATA = "STALE_DATA"
    HIGH_VARIANCE = "HIGH_VARIANCE"
    NO_VALID_DATA = "NO_VALID_DATA"
    SINGLE_STATION = "SINGLE_STATION"


class DataMode(str, Enum):
    """Provenance mode indicating how recommendation inputs were sourced."""

    LIVE = "LIVE"
    CACHED = "CACHED"
    SIMULATED = "SIMULATED"


class GroundType(str, Enum):
    """Classification of a registered cricket ground."""

    STADIUM = "STADIUM"
    UNIVERSITY = "UNIVERSITY"
    ACADEMY = "ACADEMY"
    MUNICIPAL = "MUNICIPAL"
    OTHER = "OTHER"


class EvidenceType(str, Enum):
    """Kind of evidence behind an AQI estimate.

    OBSERVATION: readings from physical air-quality monitoring stations.
    MODEL_FORECAST: model-generated grid-point forecasts — never physical
        station observations.
    SIMULATED: deterministic synthetic demonstration fixtures.
    """

    OBSERVATION = "OBSERVATION"
    MODEL_FORECAST = "MODEL_FORECAST"
    SIMULATED = "SIMULATED"


@dataclass(frozen=True)
class Ground:
    """Cricket ground metadata and coordinates."""

    ground_id: str
    name: str
    latitude: float
    longitude: float
    city: str = ""
    timezone: Optional[str] = None
    ground_type: Optional[str] = None
    verification_source: Optional[str] = None
    is_active: bool = True


@dataclass(frozen=True)
class StationReading:
    """Raw air-quality reading from a station or model grid point.

    ``evidence_type`` defaults to OBSERVATION for backward compatibility;
    forecast inputs and simulated fixtures must set it explicitly.
    """

    station_id: str
    latitude: Optional[float]
    longitude: Optional[float]
    aqi: Optional[float]
    observed_at: Optional[str]
    evidence_type: EvidenceType = EvidenceType.OBSERVATION


@dataclass(frozen=True)
class WeightedStation:
    """Valid contributing station with spatiotemporal weights."""

    station_id: str
    distance_km: float
    age_hours: float
    aqi: float
    raw_weight: float
    normalized_weight: float
    evidence_type: EvidenceType = EvidenceType.OBSERVATION

    def to_dict(self) -> dict[str, object]:
        """Serialize contributing station details."""
        return {
            "station_id": self.station_id,
            "distance_km": round(self.distance_km, 4),
            "age_hours": round(self.age_hours, 4),
            "aqi": round(self.aqi, 2),
            "raw_weight": self.raw_weight,
            "normalized_weight": self.normalized_weight,
            "evidence_type": self.evidence_type.value,
        }


@dataclass(frozen=True)
class FreshnessResult:
    """Outcome of station data freshness evaluation."""

    freshest_age_hours: Optional[float]
    is_stale: bool
    confidence_cap: Optional[ConfidenceLevel]
    block_go: bool
    flags: tuple[ScoringFlag, ...] = ()


@dataclass(frozen=True)
class DisagreementResult:
    """Outcome of nearby station disagreement detection."""

    has_disagreement: bool
    spread_aqi: Optional[float]
    compared_station_ids: tuple[str, ...]
    explanation: Optional[str] = None
    flags: tuple[ScoringFlag, ...] = ()


@dataclass(frozen=True)
class SessionThresholds:
    """Configurable AQI thresholds for a specific session type.

    These thresholds are operational configuration values, not medical or
    regulatory exposure limits.
    """

    caution_aqi: float
    hold_aqi: float

    def __post_init__(self) -> None:
        if self.caution_aqi < 0 or self.hold_aqi < self.caution_aqi:
            raise ValueError(
                "SessionThresholds require 0 <= caution_aqi <= hold_aqi."
            )


@dataclass(frozen=True)
class ScoringResult:
    """Complete reliability scoring output for a ground and session."""

    ground_id: str
    session_type: SessionType
    estimated_aqi: Optional[float]
    effective_aqi: Optional[float]
    confidence: ConfidenceLevel
    confidence_percentage: float
    verdict: Verdict
    flags: tuple[ScoringFlag, ...]
    contributing_stations: tuple[WeightedStation, ...]
    generated_at: str
    explanation: Optional[str] = None
    freshest_age_hours: Optional[float] = None
    confidence_penalty: Optional[float] = None
    recommendation_id: Optional[str] = None
    window_id: Optional[str] = None
    window_start: Optional[str] = None
    window_end: Optional[str] = None
    practice_date: Optional[str] = None
    timezone: Optional[str] = None
    data_mode: Optional[DataMode] = None
    source_provider: Optional[str] = None
    source_timestamp: Optional[str] = None
    forecast_valid_from: Optional[str] = None
    forecast_valid_until: Optional[str] = None
    evidence_type: Optional[EvidenceType] = None
    source_model: Optional[str] = None
    aqi_standard: Optional[str] = None

    def to_dict(self) -> dict[str, object]:
        """Serialize scoring result to a JSON-compatible dictionary."""
        return {
            "recommendation_id": self.recommendation_id,
            "ground_id": self.ground_id,
            "session_type": self.session_type.value,
            "window_id": self.window_id,
            "window_start": self.window_start,
            "window_end": self.window_end,
            "practice_date": self.practice_date,
            "timezone": self.timezone,
            "estimated_aqi": (
                round(self.estimated_aqi, 2)
                if self.estimated_aqi is not None
                else None
            ),
            "confidence_penalty": (
                round(self.confidence_penalty, 2)
                if self.confidence_penalty is not None
                else None
            ),
            "effective_aqi": (
                round(self.effective_aqi, 2)
                if self.effective_aqi is not None
                else None
            ),
            "confidence": self.confidence.value,
            "confidence_percentage": round(self.confidence_percentage, 1),
            "verdict": self.verdict.value,
            "flags": [flag.value for flag in self.flags],
            "contributing_stations": [
                station.to_dict() for station in self.contributing_stations
            ],
            "data_mode": self.data_mode.value if self.data_mode is not None else None,
            "source_provider": self.source_provider,
            "source_timestamp": self.source_timestamp,
            "forecast_valid_from": self.forecast_valid_from,
            "forecast_valid_until": self.forecast_valid_until,
            "evidence_type": (
                self.evidence_type.value if self.evidence_type is not None else None
            ),
            "source_model": self.source_model,
            "aqi_standard": self.aqi_standard,
            "generated_at": self.generated_at,
            "explanation": self.explanation,
        }


@dataclass(frozen=True)
class RankedGround:
    """A scored ground paired with its 1-based ranking position."""

    rank: int
    result: ScoringResult
    metadata: dict[str, object] = field(default_factory=dict)
