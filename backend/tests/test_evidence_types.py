"""Tests for explicit evidence types: OBSERVATION vs MODEL_FORECAST vs SIMULATED.

Phase 2 guarantees that model-generated forecasts are never represented as
physical station observations, that issue time stays separate from forecast
validity, and that simulated fixtures remain visibly distinct.
"""

from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.models.scoring import (
    ConfidenceLevel,
    DataMode,
    EvidenceType,
    Ground,
    ScoringFlag,
    SessionType,
    StationReading,
    Verdict,
)
from src.services.scoring_engine import ScoringEngine
from src.services.window_config import DEFAULT_PRACTICE_WINDOWS
from src.services.window_scoring import (
    ForecastWindowInput,
    score_ground_window,
    score_windows,
)

REF_TIME = datetime(2026, 12, 20, 4, 0, 0, tzinfo=timezone.utc)
GROUND = Ground("g-alpha", "Alpha", 18.9389, 72.8258, "Mumbai")
WINDOW = DEFAULT_PRACTICE_WINDOWS["EARLY_MORNING"]

FORECAST_STATIONS = [
    StationReading("grid-a1", 18.9389, 72.8258, 70.0, "2026-12-20T03:45:00Z"),
    StationReading("grid-a2", 18.9420, 72.8290, 74.0, "2026-12-20T03:45:00Z"),
]

OBSERVATION_STATIONS = [
    StationReading("st-1", 18.9389, 72.8258, 70.0, "2026-12-20T03:45:00Z"),
    StationReading("st-2", 18.9420, 72.8290, 74.0, "2026-12-20T03:45:00Z"),
]


def _forecast_input(**overrides) -> ForecastWindowInput:
    kwargs = dict(
        stations=FORECAST_STATIONS,
        provider="test-forecast-provider",
        issued_at="2026-12-20T03:45:00Z",
        valid_from="2026-12-21T06:00:00+05:30",
        valid_until="2026-12-21T08:00:00+05:30",
        model="test-model-v1",
        is_cached=False,
    )
    kwargs.update(overrides)
    return ForecastWindowInput(**kwargs)


class TestEvidenceTypeSeparation(unittest.TestCase):
    """Observation, forecast and simulated evidence stay distinguishable."""

    def setUp(self) -> None:
        self.engine = ScoringEngine()

    def test_observation_readings_default_to_observation(self) -> None:
        result = self.engine.score_ground(
            GROUND, OBSERVATION_STATIONS, SessionType.HIGH_INTENSITY, REF_TIME
        )
        self.assertEqual(result.evidence_type, EvidenceType.OBSERVATION)
        for st in result.contributing_stations:
            self.assertEqual(st.evidence_type, EvidenceType.OBSERVATION)
            self.assertEqual(st.evidence_type.value, "OBSERVATION")

    def test_station_reading_explicit_evidence_type_roundtrip(self) -> None:
        reading = StationReading(
            "x", 1.0, 1.0, 50.0, "2026-12-20T03:00:00Z",
            evidence_type=EvidenceType.SIMULATED,
        )
        self.assertEqual(reading.evidence_type, EvidenceType.SIMULATED)
        # Backward-compatible positional construction still works.
        legacy = StationReading("y", 1.0, 1.0, 50.0, "2026-12-20T03:00:00Z")
        self.assertEqual(legacy.evidence_type, EvidenceType.OBSERVATION)

    def test_forecast_result_is_model_forecast_not_station(self) -> None:
        result = score_ground_window(
            ground=GROUND,
            session_type=SessionType.HIGH_INTENSITY,
            window=WINDOW,
            practice_date="2026-12-21",
            forecast_input=_forecast_input(),
            allow_simulated=False,
            reference_time=REF_TIME,
        )
        self.assertEqual(result.evidence_type, EvidenceType.MODEL_FORECAST)
        self.assertEqual(result.data_mode, DataMode.LIVE)
        self.assertEqual(result.source_provider, "test-forecast-provider")
        self.assertEqual(result.source_model, "test-model-v1")
        self.assertEqual(result.source_timestamp, "2026-12-20T03:45:00Z")
        # Grid points are evidence-typed, never physical stations.
        for st in result.contributing_stations:
            self.assertEqual(st.evidence_type, EvidenceType.MODEL_FORECAST)
        payload = result.to_dict()
        self.assertEqual(payload["evidence_type"], "MODEL_FORECAST")
        self.assertEqual(payload["source_model"], "test-model-v1")
        self.assertEqual(
            payload["contributing_stations"][0]["evidence_type"],
            "MODEL_FORECAST",
        )

    def test_forecast_issue_time_separate_from_valid_time(self) -> None:
        result = score_ground_window(
            ground=GROUND,
            session_type=SessionType.HIGH_INTENSITY,
            window=WINDOW,
            practice_date="2026-12-21",
            forecast_input=_forecast_input(
                issued_at="2026-12-20T03:45:00Z",
                valid_from="2026-12-21T06:00:00+05:30",
                valid_until="2026-12-21T08:00:00+05:30",
            ),
            allow_simulated=False,
            reference_time=REF_TIME,
        )
        # Issue age is measured from issued_at (0.25h), NOT the future window.
        self.assertAlmostEqual(result.freshest_age_hours, 0.25, places=6)
        self.assertEqual(result.source_timestamp, "2026-12-20T03:45:00Z")
        self.assertEqual(
            result.forecast_valid_from, "2026-12-21T06:00:00+05:30"
        )
        self.assertEqual(
            result.forecast_valid_until, "2026-12-21T08:00:00+05:30"
        )

    def test_forecast_confidence_capped_at_medium(self) -> None:
        result = score_ground_window(
            ground=GROUND,
            session_type=SessionType.HIGH_INTENSITY,
            window=WINDOW,
            practice_date="2026-12-21",
            forecast_input=_forecast_input(),
            allow_simulated=False,
            reference_time=REF_TIME,
        )
        self.assertNotEqual(result.confidence, ConfidenceLevel.HIGH)
        self.assertLessEqual(result.confidence_percentage, 74.9)

    def test_expired_forecast_issue_age_returns_unverified(self) -> None:
        # Issued 4h ago -> beyond the 3h forecast issue-age limit.
        result = score_ground_window(
            ground=GROUND,
            session_type=SessionType.HIGH_INTENSITY,
            window=WINDOW,
            practice_date="2026-12-21",
            forecast_input=_forecast_input(issued_at="2026-12-20T00:00:00Z"),
            allow_simulated=False,
            reference_time=REF_TIME,
        )
        self.assertEqual(result.evidence_type, EvidenceType.MODEL_FORECAST)
        self.assertEqual(result.verdict, Verdict.UNVERIFIED)
        self.assertIsNone(result.estimated_aqi)
        self.assertIsNone(result.effective_aqi)
        self.assertIn(ScoringFlag.STALE_DATA, result.flags)
        self.assertEqual(result.contributing_stations, ())

    def test_missing_or_invalid_issue_time_returns_unverified(self) -> None:
        for bad_issued in (None, "not-a-timestamp"):
            result = score_ground_window(
                ground=GROUND,
                session_type=SessionType.HIGH_INTENSITY,
                window=WINDOW,
                practice_date="2026-12-21",
                forecast_input=_forecast_input(issued_at=bad_issued),
                allow_simulated=False,
                reference_time=REF_TIME,
            )
            self.assertEqual(result.verdict, Verdict.UNVERIFIED)
            self.assertIn(ScoringFlag.NO_VALID_DATA, result.flags)
            self.assertIsNone(result.estimated_aqi)

    def test_future_issue_time_rejected(self) -> None:
        result = score_ground_window(
            ground=GROUND,
            session_type=SessionType.HIGH_INTENSITY,
            window=WINDOW,
            practice_date="2026-12-21",
            forecast_input=_forecast_input(issued_at="2026-12-20T05:00:00Z"),
            allow_simulated=False,
            reference_time=REF_TIME,
        )
        self.assertEqual(result.verdict, Verdict.UNVERIFIED)
        self.assertIsNone(result.estimated_aqi)

    def test_empty_forecast_stations_returns_unverified(self) -> None:
        result = score_ground_window(
            ground=GROUND,
            session_type=SessionType.HIGH_INTENSITY,
            window=WINDOW,
            practice_date="2026-12-21",
            forecast_input=_forecast_input(stations=[]),
            allow_simulated=False,
            reference_time=REF_TIME,
        )
        self.assertEqual(result.verdict, Verdict.UNVERIFIED)
        self.assertIn(ScoringFlag.NO_VALID_DATA, result.flags)
        self.assertEqual(result.evidence_type, EvidenceType.MODEL_FORECAST)

    def test_cached_forecast_keeps_cached_mode_and_evidence_type(self) -> None:
        result = score_ground_window(
            ground=GROUND,
            session_type=SessionType.HIGH_INTENSITY,
            window=WINDOW,
            practice_date="2026-12-21",
            forecast_input=_forecast_input(is_cached=True),
            allow_simulated=False,
            reference_time=REF_TIME,
        )
        self.assertEqual(result.data_mode, DataMode.CACHED)
        self.assertEqual(result.evidence_type, EvidenceType.MODEL_FORECAST)

    def test_simulated_results_tagged_simulated_end_to_end(self) -> None:
        ranked = score_windows(
            [GROUND],
            SessionType.HIGH_INTENSITY,
            practice_date="2026-12-21",
            reference_time=REF_TIME,
        )
        self.assertTrue(ranked)
        for item in ranked:
            self.assertEqual(item.result.data_mode, DataMode.SIMULATED)
            self.assertEqual(item.result.evidence_type, EvidenceType.SIMULATED)
            for st in item.result.contributing_stations:
                self.assertEqual(st.evidence_type, EvidenceType.SIMULATED)
            self.assertEqual(
                item.result.to_dict()["evidence_type"], "SIMULATED"
            )

    def test_simulated_vs_observation_vs_forecast_all_distinct(self) -> None:
        obs = self.engine.score_ground(
            GROUND, OBSERVATION_STATIONS, SessionType.HIGH_INTENSITY, REF_TIME
        )
        fc = score_ground_window(
            ground=GROUND,
            session_type=SessionType.HIGH_INTENSITY,
            window=WINDOW,
            practice_date="2026-12-21",
            forecast_input=_forecast_input(),
            allow_simulated=False,
            reference_time=REF_TIME,
        )
        sim = score_windows(
            [GROUND], SessionType.HIGH_INTENSITY,
            practice_date="2026-12-21", reference_time=REF_TIME,
        )[0].result
        self.assertEqual(
            {obs.evidence_type, fc.evidence_type, sim.evidence_type},
            {EvidenceType.OBSERVATION, EvidenceType.MODEL_FORECAST, EvidenceType.SIMULATED},
        )

    def test_invalid_evidence_type_string_rejected(self) -> None:
        with self.assertRaises(ValueError):
            EvidenceType("NOT_A_TYPE")

    def test_observation_stale_station_behaviour_unchanged(self) -> None:
        # Phase 1 semantics preserved: all-stale observations -> UNVERIFIED.
        stale = [
            StationReading("st-1", 18.9389, 72.8258, 50.0, "2026-12-20T00:00:00Z"),
        ]
        result = self.engine.score_ground(
            GROUND, stale, SessionType.HIGH_INTENSITY, REF_TIME
        )
        self.assertEqual(result.evidence_type, EvidenceType.OBSERVATION)
        self.assertEqual(result.verdict, Verdict.UNVERIFIED)
        self.assertIn(ScoringFlag.STALE_DATA, result.flags)
        self.assertIsNone(result.estimated_aqi)


if __name__ == "__main__":
    unittest.main()
