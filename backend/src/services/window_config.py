"""Configurable practice time windows and timezone resolution.

Disclaimer:
    DEFAULT_PRACTICE_WINDOWS are initial MVP demonstration windows, not claims
    about the safest times for outdoor cricket activity.
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from typing import Mapping, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_GROUND_TIMEZONE = "Asia/Kolkata"


@dataclass(frozen=True)
class PracticeWindow:
    """A candidate practice time window in local ground time."""

    window_id: str
    start_time: str
    end_time: str
    label: str

    @property
    def start_hour_minute(self) -> tuple[int, int]:
        hour, minute = self.start_time.split(":")
        return int(hour), int(minute)

    @property
    def end_hour_minute(self) -> tuple[int, int]:
        hour, minute = self.end_time.split(":")
        return int(hour), int(minute)


DEFAULT_PRACTICE_WINDOWS: dict[str, PracticeWindow] = {
    "EARLY_MORNING": PracticeWindow(
        window_id="EARLY_MORNING",
        start_time="06:00",
        end_time="08:00",
        label="Early Morning",
    ),
    "MORNING": PracticeWindow(
        window_id="MORNING",
        start_time="08:00",
        end_time="10:00",
        label="Morning",
    ),
    "EVENING": PracticeWindow(
        window_id="EVENING",
        start_time="16:00",
        end_time="18:00",
        label="Evening",
    ),
}


def resolve_window(
    window_id: str,
    windows: Optional[Mapping[str, PracticeWindow]] = None,
) -> PracticeWindow:
    """Resolve a window identifier into a PracticeWindow configuration."""
    if not window_id or not isinstance(window_id, str):
        raise ValueError("Window identifier must be a non-empty string.")
    active_windows = windows or DEFAULT_PRACTICE_WINDOWS
    normalized = window_id.strip().upper()
    if normalized in active_windows:
        return active_windows[normalized]
    supported = ", ".join(sorted(active_windows.keys()))
    raise ValueError(
        f"Unsupported window '{window_id}'. Supported windows: {supported}."
    )


def resolve_ground_timezone(
    ground_timezone: Optional[str],
    default_timezone: str = DEFAULT_GROUND_TIMEZONE,
) -> str:
    """Validate and return the ground's IANA timezone, or explicit default."""
    candidate = (ground_timezone or default_timezone).strip()
    try:
        ZoneInfo(candidate)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Invalid IANA timezone '{candidate}'.") from exc
    return candidate


def resolve_practice_date(
    date_str: Optional[str],
    timezone_name: str,
    reference_time: Optional[datetime] = None,
) -> str:
    """Validate a YYYY-MM-DD practice date or compute today in ground timezone."""
    if date_str is not None:
        cleaned = date_str.strip()
        try:
            date.fromisoformat(cleaned)
        except ValueError as exc:
            raise ValueError(
                f"Invalid practice date '{date_str}'. Expected YYYY-MM-DD."
            ) from exc
        return cleaned

    tz = ZoneInfo(resolve_ground_timezone(timezone_name))
    ref_utc = (
        reference_time.astimezone(timezone.utc)
        if reference_time is not None and reference_time.tzinfo is not None
        else (
            reference_time.replace(tzinfo=timezone.utc)
            if reference_time is not None
            else datetime.now(timezone.utc)
        )
    )
    return ref_utc.astimezone(tz).date().isoformat()


def compute_window_bounds(
    practice_date: str,
    window: PracticeWindow,
    timezone_name: str,
) -> tuple[str, str]:
    """Compute timezone-aware ISO-8601 start and end timestamps for a window."""
    parsed_date = date.fromisoformat(practice_date)
    tz = ZoneInfo(resolve_ground_timezone(timezone_name))

    start_h, start_m = window.start_hour_minute
    end_h, end_m = window.end_hour_minute

    start_dt = datetime.combine(parsed_date, time(start_h, start_m), tzinfo=tz)
    end_dt = datetime.combine(parsed_date, time(end_h, end_m), tzinfo=tz)
    return start_dt.isoformat(), end_dt.isoformat()
