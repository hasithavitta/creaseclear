"""Mapping between public API session names and internal SessionType values."""

from src.models.scoring import SessionType

# Public API session aliases mapped to internal SessionType enum values.
API_SESSION_MAP: dict[str, SessionType] = {
    "match": SessionType.FULL_MATCH_SIM,
    "full_match_sim": SessionType.FULL_MATCH_SIM,
    "bowling": SessionType.HIGH_INTENSITY,
    "high_intensity": SessionType.HIGH_INTENSITY,
    "conditioning": SessionType.HIGH_INTENSITY,
    "fielding": SessionType.LIGHT_DRILLS,
    "light_drills": SessionType.LIGHT_DRILLS,
    "light": SessionType.LIGHT_DRILLS,
    "recovery": SessionType.LIGHT_DRILLS,
}


def resolve_session_type(session_name: str | None) -> SessionType:
    """Resolve an API session query/body string into a SessionType enum.

    Defaults to HIGH_INTENSITY ('bowling') when session_name is None or empty.
    Raises ValueError for unrecognized session names.
    """
    if session_name is None or not session_name.strip():
        return SessionType.HIGH_INTENSITY

    normalized = session_name.strip().lower()
    if normalized in API_SESSION_MAP:
        return API_SESSION_MAP[normalized]

    supported = ", ".join(sorted(API_SESSION_MAP.keys()))
    raise ValueError(
        f"Unsupported session '{session_name}'. Supported values: {supported}."
    )
