"""Unit tests for spatiotemporal weighting and invalid input handling."""

from datetime import datetime, timezone
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.models.scoring import Ground, StationReading
from src.services.weighting import compute_raw_weight, weight_stations

REF_TIME = datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)
GROUND = Ground(
    ground_id="g-wankhede",
    name="Wankhede Stadium",
    latitude=18.9389,
    longitude=72.8258,
    city="Mumbai",
)


class TestWeighting(unittest.TestCase):
    """Tests for spatiotemporal weight formula, normalization, and edge cases."""

    def test_distance_weighting_decay(self) -> None:
        w_near = compute_raw_weight(distance_km=0.5, age_hours=0.0)
        w_far = compute_raw_weight(distance_km=4.5, age_hours=0.0)

        self.assertAlmostEqual(w_near, 1.0 / (1.0**1.5), places=9)
        self.assertAlmostEqual(w_far, 1.0 / (5.0**1.5), places=9)
        self.assertGreater(w_near, w_far)

    def test_time_decay(self) -> None:
        w_fresh = compute_raw_weight(distance_km=1.5, age_hours=0.0)
        w_two_hours = compute_raw_weight(distance_km=1.5, age_hours=2.0)

        expected_ratio = math.exp(-1.0)
        self.assertAlmostEqual(w_two_hours / w_fresh, expected_ratio, places=9)

    def test_normalized_weights_sum_to_one_and_weighted_aqi(self) -> None:
        # Station A is at the exact ground coordinates, 0 hours old.
        # Station B is ~1.11 km north, 2 hours old.
        stations = [
            StationReading(
                station_id="st-a",
                latitude=18.9389,
                longitude=72.8258,
                aqi=80.0,
                observed_at="2026-12-20T10:00:00Z",
            ),
            StationReading(
                station_id="st-b",
                latitude=18.9489,
                longitude=72.8258,
                aqi=140.0,
                observed_at="2026-12-20T08:00:00Z",
            ),
        ]

        weighted, estimated_aqi = weight_stations(GROUND, stations, REF_TIME)
        self.assertEqual(len(weighted), 2)
        self.assertIsNotNone(estimated_aqi)

        weight_sum = sum(item.normalized_weight for item in weighted)
        self.assertAlmostEqual(weight_sum, 1.0, places=9)

        expected_aqi = sum(item.normalized_weight * item.aqi for item in weighted)
        assert estimated_aqi is not None
        self.assertAlmostEqual(estimated_aqi, expected_aqi, places=9)
        # Closer and fresher station A (AQI 80) must dominate.
        self.assertLess(estimated_aqi, 100.0)

    def test_empty_station_collection(self) -> None:
        weighted, estimated_aqi = weight_stations(GROUND, [], REF_TIME)
        self.assertEqual(weighted, ())
        self.assertIsNone(estimated_aqi)

    def test_invalid_coordinates_and_readings_are_skipped(self) -> None:
        stations = [
            StationReading("st-no-coords", None, 72.82, 90.0, "2026-12-20T09:30:00Z"),
            StationReading("st-bad-lat", 95.0, 72.82, 90.0, "2026-12-20T09:30:00Z"),
            StationReading("st-neg-aqi", 18.94, 72.82, -5.0, "2026-12-20T09:30:00Z"),
            StationReading("st-nan-aqi", 18.94, 72.82, float("nan"), "2026-12-20T09:30:00Z"),
            StationReading("st-none-aqi", 18.94, 72.82, None, "2026-12-20T09:30:00Z"),
            StationReading("st-future", 18.94, 72.82, 50.0, "2026-12-20T11:00:00Z"),
            StationReading("st-bad-ts", 18.94, 72.82, 50.0, "not-a-timestamp"),
            StationReading("st-valid", 18.9389, 72.8258, 72.0, "2026-12-20T09:30:00Z"),
        ]

        weighted, estimated_aqi = weight_stations(GROUND, stations, REF_TIME)
        self.assertEqual(len(weighted), 1)
        self.assertEqual(weighted[0].station_id, "st-valid")
        self.assertAlmostEqual(weighted[0].normalized_weight, 1.0, places=9)
        assert estimated_aqi is not None
        self.assertAlmostEqual(estimated_aqi, 72.0, places=9)

    def test_all_invalid_aqi_returns_empty_safely(self) -> None:
        stations = [
            StationReading("st-1", 18.94, 72.82, -10.0, "2026-12-20T09:30:00Z"),
            StationReading("st-2", 18.94, 72.82, float("inf"), "2026-12-20T09:30:00Z"),
        ]
        weighted, estimated_aqi = weight_stations(GROUND, stations, REF_TIME)
        self.assertEqual(weighted, ())
        self.assertIsNone(estimated_aqi)


if __name__ == "__main__":
    unittest.main()
