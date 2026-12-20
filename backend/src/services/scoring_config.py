"""Centralized prototype configuration for confidence-adjusted Effective AQI.

Disclaimer:
    DEFAULT_CONFIDENCE_PENALTIES contains prototype engineering assumptions
    used to penalize lower-confidence air-quality estimates during ground
    ranking. They are NOT medically validated coefficients.
"""

from typing import Mapping, Optional

from src.models.scoring import ConfidenceLevel

DEFAULT_CONFIDENCE_PENALTIES: dict[ConfidenceLevel, float] = {
    ConfidenceLevel.HIGH: 0.0,
    ConfidenceLevel.MEDIUM: 15.0,
    ConfidenceLevel.LOW: 30.0,
}


def get_confidence_penalty(
    confidence: ConfidenceLevel,
    penalties: Optional[Mapping[ConfidenceLevel, float]] = None,
) -> float:
    """Return the configured AQI penalty for a given confidence level."""
    active_penalties = penalties or DEFAULT_CONFIDENCE_PENALTIES
    if confidence not in active_penalties:
        raise ValueError(
            f"No confidence penalty configured for '{confidence.value}'."
        )
    return float(active_penalties[confidence])
