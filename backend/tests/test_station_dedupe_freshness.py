"""Regression tests for latest-per-station deduplication and per-station freshness.

Covers Backend Phase 1 correctness fixes:
- Multiple snapshots from the same physical station contribute only once,
  using the latest valid observation.
- Observations older than the 3-hour freshness threshold are excluded from
  weighted AQI, disagreement detection and provenance.
- All-stale inputs produce an honest UNVERIFIED result with null AQI.
- Behaviour is deterministic regardless of input ordering.
"""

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
from src.services.weighting import weight_stations

REF_TIME = datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)
GROUND = Ground(
    ground_id="g-wankhede",
    name="Wankhede Stadium",
    latitude=18.9389,
    longitude=72.8258,
    city="Mumbai",
)

# ~0.5 km north of the ground; ~2 km east for a second distinct station.
NEAR = (18.9434, 72.8258)
FARTHER = (18.9389, 72.8450)


def _reading(
    station_id: str,
    coords: tuple[float, float],
    aqi: float,
    observed_at: str,
) -> StationReading:
    return StationReading(station_id, coords[0], coords[1], aqi, observed_at)


class TestLatestPerStationDedup(unittest.TestCase):
    """Task 1: one contribution per physical station, latest valid wins."""

    def test_duplicate_snapshots_contribute_once_with_latest_aqi(self) -> None:
        stations = [
            _reading("st-1", NEAR, 60.0, "2026-12-20T07:00:00Z"),  # 3h old, stale
            _reading("st-1", NEAR, 90.0, "2026-12-20T09:30:00Z"),  # 0.5h old
            _reading("st-1", NEAR, 200.0, "2026-12-20T09:00:00Z"),  # 1h old
        ]
        weighted, estimated = weight_stations(GROUND, stations, REF_TIME)

        self.assertEqual(len(weighted), 1)
        self.assertEqual(weighted[0].station_id, "st-1")
        self.assertAlmostEqual(weighted[0].aqi, 90.0, places=9)
        self.assertAlmostEqual(weighted[0].age_hours, 0.5, places=9)
        assert estimated is not None
        self.assertAlmostEqual(estimated, 90.0, places=9)

    def test_latest_valid_falls_back_when_newest_is_invalid(self) -> None:
        stations = [
            _reading("st-1", NEAR, 80.0, "2026-12-20T09:00:00Z"),   # valid, 1h
            _reading("st-1", NEAR, 999.0, "not-a-timestamp"),      # invalid ts
            _reading("st-1", NEAR, 999.0, "2026-12-20T11:00:00Z"), # future
        ]
        weighted, estimated = weight_stations(GROUND, stations, REF_TIME)

        self.assertEqual(len(weighted), 1)
        self.assertAlmostEqual(weighted[0].aqi, 80.0, places=9)
        assert estimated is not None
        self.assertAlmostEqual(estimated, 80.0, places=9)

    def test_distinct_stations_with_identical_aqi_both_contribute(self) -> None:
        stations = [
            _reading("st-1", NEAR, 75.0, "2026-12-20T09:45:00Z"),
            _reading("st-2", FARTHER, 75.0, "2026-12-20T09:45:00Z"),
        ]
        weighted, _ = weight_stations(GROUND, stations, REF_TIME)
        self.assertEqual({w.station_id for w in weighted}, {"st-1", "st-2"})

    def test_duplicate_station_ids_with_different_aqi_deterministic(self) -> None:
        base = [
            _reading("st-1", NEAR, 60.0, "2026-12-20T09:30:00Z"),
            _reading("st-2", FARTHER, 120.0, "2026-12-20T09:30:00Z"),
            _reading("st-1", NEAR, 60.0, "2026-12-20T08:30:00Z"),  # older dup
        ]
        shuffled = list(reversed(base))
        w1, e1 = weight_stations(GROUND, base, REF_TIME)
        w2, e2 = weight_stations(GROUND, shuffled, REF_TIME)

        self.assertEqual(
            [(w.station_id, w.aqi) for w in w1],
            [(w.station_id, w.aqi) for w in w2],
        )
        self.assertEqual(e1, e2)
        self.assertEqual(len(w1), 2)
        st1 = next(w for w in w1 if w.station_id == "st-1")
        self.assertAlmostEqual(st1.aqi, 60.0, places=9)
        self.assertAlmostEqual(st1.age_hours, 0.5, places=9)


class TestPerStationFreshness(unittest.TestCase):
    """Task 2: >3h observations never influence the estimate."""

    def setUp(self) -> None:
        self.engine = ScoringEngine()

    def test_stale_station_excluded_from_estimate_and_provenance(self) -> None:
        stations = [
            _reading("st-fresh", NEAR, 50.0, "2026-12-20T09:30:00Z"),   # 0.5h
            _reading("st-stale", FARTHER, 300.0, "2026-12-20T05:00:00Z"),  # 5h
        ]
        result = self.engine.score_ground(
            GROUND, stations, SessionType.FULL_MATCH_SIM, REF_TIME
        )

        # Only the fresh station contributes to AQI and provenance.
        self.assertEqual(len(result.contributing_stations), 1)
        self.assertEqual(result.contributing_stations[0].station_id, "st-fresh")
        assert result.estimated_aqi is not None
        self.assertAlmostEqual(result.estimated_aqi, 50.0, places=6)
        self.assertEqual(result.verdict, Verdict.GO)
        self.assertNotIn(ScoringFlag.STALE_DATA, result.flags)

    def test_old_station_cannot_influence_aqi_when_another_is_fresh(self) -> None:
        # Without per-station exclusion the weighted mean would be pulled
        # toward the stale station's extreme AQI.
        stations = [
            _reading("st-fresh", NEAR, 50.0, "2026-12-20T09:30:00Z"),
            _reading("st-old", FARTHER, 400.0, "2026-12-20T04:00:00Z"),  # 6h
        ]
        result = self.engine.score_ground(
            GROUND, stations, SessionType.HIGH_INTENSITY, REF_TIME
        )
        assert result.estimated_aqi is not None
        self.assertAlmostEqual(result.estimated_aqi, 50.0, places=6)

    def test_all_stations_stale_returns_unverified_null_aqi(self) -> None:
        stations = [
            _reading("st-1", NEAR, 60.0, "2026-12-20T05:00:00Z"),   # 5h
            _reading("st-2", FARTHER, 70.0, "2026-12-20T06:00:00Z"),  # 4h
        ]
        result = self.engine.score_ground(
            GROUND, stations, SessionType.LIGHT_DRILLS, REF_TIME
        )

        self.assertIsNone(result.estimated_aqi)
        self.assertIsNone(result.effective_aqi)
        self.assertIsNone(result.confidence_penalty)
        self.assertEqual(result.confidence, ConfidenceLevel.LOW)
        self.assertEqual(result.verdict, Verdict.UNVERIFIED)
        self.assertIn(ScoringFlag.STALE_DATA, result.flags)
        self.assertEqual(result.contributing_stations, ())

    def test_freshness_boundary_exactly_three_hours_contributes(self) -> None:
        stations = [
            _reading("st-1", NEAR, 60.0, "2026-12-20T07:00:00Z"),  # exactly 3.0h
        ]
        result = self.engine.score_ground(
            GROUND, stations, SessionType.LIGHT_DRILLS, REF_TIME
        )
        self.assertIsNotNone(result.estimated_aqi)
        self.assertNotIn(ScoringFlag.STALE_DATA, result.flags)

    def test_future_timestamps_rejected_per_station(self) -> None:
        stations = [
            _reading("st-future", NEAR, 60.0, "2026-12-20T11:00:00Z"),
            _reading("st-past", FARTHER, 80.0, "2026-12-20T09:00:00Z"),
        ]
        result = self.engine.score_ground(
            GROUND, stations, SessionType.FULL_MATCH_SIM, REF_TIME
        )
        self.assertEqual(len(result.contributing_stations), 1)
        self.assertEqual(result.contributing_stations[0].station_id, "st-past")

    def test_disagreement_excludes_stale_station(self) -> None:
        # st-stale reads 300 AQI (>60 spread vs st-fresh's 50) but is 5h old;
        # after exclusion there is only one contributor -> no HIGH_VARIANCE.
        stations = [
            _reading("st-fresh", NEAR, 50.0, "2026-12-20T09:30:00Z"),
            _reading("st-stale", FARTHER, 300.0, "2026-12-20T05:00:00Z"),
        ]
        result = self.engine.score_ground(
            GROUND, stations, SessionType.FULL_MATCH_SIM, REF_TIME
        )
        self.assertNotIn(ScoringFlag.HIGH_VARIANCE, result.flags)
        self.assertIsNone(result.explanation)

    def test_disagreement_still_flags_among_fresh_stations(self) -> None:
        stations = [
            _reading("st-low", NEAR, 50.0, "2026-12-20T09:30:00Z"),
            _reading("st-high", FARTHER, 140.0, "2026-12-20T09:30:00Z"),
            _reading("st-stale", NEAR, 500.0, "2026-12-20T05:00:00Z"),
        ]
        result = self.engine.score_ground(
            GROUND, stations, SessionType.FULL_MATCH_SIM, REF_TIME
        )
        self.assertIn(ScoringFlag.HIGH_VARIANCE, result.flags)
        assert result.explanation is not None
        # Explanation must only reference the fresh compared stations.
        self.assertNotIn("st-stale", result.explanation)

    def test_deterministic_output_across_input_orderings(self) -> None:
        stations = [
            _reading("st-1", NEAR, 60.0, "2026-12-20T09:30:00Z"),
            _reading("st-1", NEAR, 90.0, "2026-12-20T08:30:00Z"),
            _reading("st-2", FARTHER, 120.0, "2026-12-20T09:30:00Z"),
            _reading("st-3", NEAR, 70.0, "2026-12-20T05:00:00Z"),  # stale
        ]
        r1 = self.engine.score_ground(
            GROUND, stations, SessionType.HIGH_INTENSITY, REF_TIME
        )
        r2 = self.engine.score_ground(
            GROUND, list(reversed(stations)), SessionType.HIGH_INTENSITY, REF_TIME
        )
        self.assertEqual(r1.to_dict(), r2.to_dict())
        self.assertEqual(
            [s.station_id for s in r1.contributing_stations],
            [s.station_id for s in r2.contributing_stations],
        )


if __name__ == "__main__":
    unittest.main()
