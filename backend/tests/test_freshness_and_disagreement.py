"""Unit tests for freshness enforcement and disagreement detection."""

from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.models.scoring import (
    ConfidenceLevel,
    Ground,
    ScoringFlag,
    SessionType,
    StationReading,
    Verdict,
)
from src.services.scoring_engine import ScoringEngine

REF_TIME = datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)
GROUND = Ground(
    ground_id="g-chinnaswamy",
    name="M. Chinnaswamy Stadium",
    latitude=12.9788,
    longitude=77.5996,
    city="Bengaluru",
)


class TestFreshnessAndDisagreement(unittest.TestCase):
    """Tests for 3-hour freshness guardrails and 60-AQI disagreement detection."""

    def setUp(self) -> None:
        self.engine = ScoringEngine()

    def test_fresh_station_allows_go_and_high_confidence(self) -> None:
        stations = [
            StationReading("st-1", 12.9788, 77.5996, 55.0, "2026-12-20T09:45:00Z"),
            StationReading("st-2", 12.9850, 77.6050, 60.0, "2026-12-20T09:30:00Z"),
        ]
        result = self.engine.score_ground(
            GROUND, stations, SessionType.FULL_MATCH_SIM, REF_TIME
        )

        self.assertEqual(result.verdict, Verdict.GO)
        self.assertEqual(result.confidence, ConfidenceLevel.HIGH)
        self.assertGreaterEqual(result.confidence_percentage, 75.0)
        self.assertNotIn(ScoringFlag.STALE_DATA, result.flags)

    def test_fresh_boundary_three_hours_not_stale(self) -> None:
        stations = [
            StationReading("st-1", 12.9788, 77.5996, 50.0, "2026-12-20T07:00:00Z"),
            StationReading("st-2", 12.9850, 77.6050, 55.0, "2026-12-20T07:00:00Z"),
        ]
        result = self.engine.score_ground(
            GROUND, stations, SessionType.LIGHT_DRILLS, REF_TIME
        )

        self.assertEqual(result.verdict, Verdict.GO)
        self.assertNotIn(ScoringFlag.STALE_DATA, result.flags)

    def test_stale_boundary_just_over_three_hours(self) -> None:
        # 3 hours and 1 minute old (> 3.0 hours) must trigger STALE_DATA.
        stations = [
            StationReading("st-1", 12.9788, 77.5996, 40.0, "2026-12-20T06:59:00Z"),
            StationReading("st-2", 12.9850, 77.6050, 45.0, "2026-12-20T06:00:00Z"),
        ]
        result = self.engine.score_ground(
            GROUND, stations, SessionType.LIGHT_DRILLS, REF_TIME
        )

        self.assertEqual(result.confidence, ConfidenceLevel.LOW)
        self.assertEqual(result.verdict, Verdict.UNVERIFIED)
        self.assertIn(ScoringFlag.STALE_DATA, result.flags)

    def test_one_stale_station_with_fresh_station_remaining(self) -> None:
        # st-stale is 5.0h old, st-fresh is 0.5h old -> freshest is 0.5h (fresh).
        stations = [
            StationReading("st-fresh", 12.9788, 77.5996, 50.0, "2026-12-20T09:30:00Z"),
            StationReading("st-stale", 12.9850, 77.6050, 60.0, "2026-12-20T05:00:00Z"),
        ]
        result = self.engine.score_ground(
            GROUND, stations, SessionType.FULL_MATCH_SIM, REF_TIME
        )

        self.assertEqual(result.verdict, Verdict.GO)
        self.assertNotIn(ScoringFlag.STALE_DATA, result.flags)

    def test_stale_station_blocks_go_and_caps_confidence_low(self) -> None:
        stations = [
            StationReading("st-1", 12.9788, 77.5996, 35.0, "2026-12-20T06:30:00Z"),
            StationReading("st-2", 12.9850, 77.6050, 40.0, "2026-12-20T05:00:00Z"),
        ]
        result = self.engine.score_ground(
            GROUND, stations, SessionType.LIGHT_DRILLS, REF_TIME
        )

        self.assertEqual(result.confidence, ConfidenceLevel.LOW)
        self.assertLessEqual(result.confidence_percentage, 35.0)
        self.assertEqual(result.verdict, Verdict.UNVERIFIED)
        self.assertIn(ScoringFlag.STALE_DATA, result.flags)

    def test_missing_stations_returns_unverified_and_low_confidence(self) -> None:
        result = self.engine.score_ground(
            GROUND, [], SessionType.FULL_MATCH_SIM, REF_TIME
        )

        self.assertIsNone(result.estimated_aqi)
        self.assertIsNone(result.effective_aqi)
        self.assertEqual(result.confidence, ConfidenceLevel.LOW)
        self.assertEqual(result.confidence_percentage, 0.0)
        self.assertEqual(result.verdict, Verdict.UNVERIFIED)
        self.assertIn(ScoringFlag.NO_VALID_DATA, result.flags)

    def test_high_disagreement_flags_and_preserves_weighted_estimate(self) -> None:
        # Both stations are within 25 km and fresh, with 80 AQI difference (> 60).
        stations = [
            StationReading("st-clean", 12.9788, 77.5996, 60.0, "2026-12-20T09:50:00Z"),
            StationReading("st-spike", 12.9900, 77.6100, 140.0, "2026-12-20T09:50:00Z"),
        ]
        result = self.engine.score_ground(
            GROUND, stations, SessionType.FULL_MATCH_SIM, REF_TIME
        )

        self.assertIn(ScoringFlag.HIGH_VARIANCE, result.flags)
        self.assertIsNotNone(result.explanation)
        assert result.explanation is not None
        self.assertIn("80.0 AQI", result.explanation)

        expected_weighted = sum(
            s.normalized_weight * s.aqi for s in result.contributing_stations
        )
        assert result.estimated_aqi is not None
        self.assertAlmostEqual(result.estimated_aqi, expected_weighted, places=9)
        # High variance should prevent HIGH confidence even on fresh stations.
        self.assertNotEqual(result.confidence, ConfidenceLevel.HIGH)

    def test_disagreement_boundary_exactly_sixty_not_flagged(self) -> None:
        stations = [
            StationReading("st-low", 12.9788, 77.5996, 50.0, "2026-12-20T09:50:00Z"),
            StationReading("st-high", 12.9900, 77.6100, 110.0, "2026-12-20T09:50:00Z"),
        ]
        result = self.engine.score_ground(
            GROUND, stations, SessionType.FULL_MATCH_SIM, REF_TIME
        )

        self.assertNotIn(ScoringFlag.HIGH_VARIANCE, result.flags)
        self.assertIsNone(result.explanation)

    def test_disagreement_boundary_just_over_sixty_flagged_with_names(self) -> None:
        stations = [
            StationReading("st-low", 12.9788, 77.5996, 50.0, "2026-12-20T09:50:00Z"),
            StationReading("st-high", 12.9900, 77.6100, 110.1, "2026-12-20T09:50:00Z"),
        ]
        result = self.engine.score_ground(
            GROUND, stations, SessionType.FULL_MATCH_SIM, REF_TIME
        )

        self.assertIn(ScoringFlag.HIGH_VARIANCE, result.flags)
        assert result.explanation is not None
        self.assertIn("st-low", result.explanation)
        self.assertIn("st-high", result.explanation)

    def test_distant_station_excluded_from_nearby_disagreement(self) -> None:
        # st-far is > 50 km away, so it should not trigger nearby HIGH_VARIANCE.
        stations = [
            StationReading("st-near", 12.9788, 77.5996, 60.0, "2026-12-20T09:50:00Z"),
            StationReading("st-far", 13.5000, 77.5996, 200.0, "2026-12-20T09:50:00Z"),
        ]
        result = self.engine.score_ground(
            GROUND, stations, SessionType.FULL_MATCH_SIM, REF_TIME
        )

        self.assertNotIn(ScoringFlag.HIGH_VARIANCE, result.flags)
        self.assertIsNone(result.explanation)


if __name__ == "__main__":
    unittest.main()
