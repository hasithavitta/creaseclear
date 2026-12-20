"""Tests for the verified ground/station registry and distance matching."""

from decimal import Decimal
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.models.registry import MonitoringStation
from src.models.scoring import Ground
from src.services.dynamodb_repository import DynamoDBRepository
from src.services.registry import (
    PILOT_GROUNDS,
    PILOT_STATIONS,
    is_valid_ground,
    is_valid_station,
    stations_for_ground,
    validate_registry,
)
from src.utils.geo import haversine_km
from tests.test_lambda_integration import _FakeDynamoDBResource, _FakeTable

WANKHEDE = next(g for g in PILOT_GROUNDS if g.ground_id == "g-wankhede")
CHINNASWAMY = next(g for g in PILOT_GROUNDS if g.ground_id == "g-chinnaswamy")
MCA_PUNE = next(g for g in PILOT_GROUNDS if g.ground_id == "g-mca-pune")
GREEN_PARK = next(g for g in PILOT_GROUNDS if g.ground_id == "g-green-park-kanpur")


class TestPilotRegistryIntegrity(unittest.TestCase):
    """The shipped pilot dataset must be internally consistent and sourced."""

    def test_pilot_registry_passes_validation(self) -> None:
        self.assertEqual(validate_registry(), [])

    def test_pilot_dataset_sizes_and_types(self) -> None:
        self.assertEqual(len(PILOT_GROUNDS), 6)
        self.assertEqual(len(PILOT_STATIONS), 7)
        types = {g.ground_type for g in PILOT_GROUNDS}
        self.assertIn("STADIUM", types)
        self.assertIn("UNIVERSITY", types)
        for ground in PILOT_GROUNDS:
            self.assertTrue(ground.is_active)
            self.assertTrue(ground.verification_source)
            self.assertEqual(ground.timezone, "Asia/Kolkata")
        for station in PILOT_STATIONS:
            self.assertTrue(station.is_active)
            self.assertTrue(station.verification_source)
            self.assertTrue(station.provider)

    def test_registry_ids_are_unique(self) -> None:
        ground_ids = [g.ground_id for g in PILOT_GROUNDS]
        station_ids = [s.station_id for s in PILOT_STATIONS]
        self.assertEqual(len(ground_ids), len(set(ground_ids)))
        self.assertEqual(len(station_ids), len(set(station_ids)))

    def test_validate_registry_detects_duplicates_and_missing_sources(self) -> None:
        dup = Ground(
            ground_id="g-wankhede",
            name="Duplicate",
            latitude=19.0,
            longitude=72.0,
        )
        unsourced = MonitoringStation(
            station_id="st-x",
            name="No Source",
            latitude=19.0,
            longitude=72.0,
            verification_source="",
        )
        issues = validate_registry(
            grounds=[WANKHEDE, dup], stations=[unsourced]
        )
        self.assertTrue(any("Duplicate ground id" in i for i in issues))
        self.assertTrue(any("missing verification_source" in i for i in issues))


class TestRegistryValidation(unittest.TestCase):
    def test_ground_backward_compatible_defaults(self) -> None:
        ground = Ground("g-x", "X Ground", 19.0, 72.0)
        self.assertTrue(ground.is_active)
        self.assertIsNone(ground.ground_type)
        self.assertIsNone(ground.verification_source)
        self.assertTrue(is_valid_ground(ground))

    def test_invalid_coordinates_rejected(self) -> None:
        bad_ground = Ground("g-bad", "Bad", 999.0, 72.0)
        bad_station = MonitoringStation(
            "st-bad", "Bad", 19.0, -999.0
        )
        self.assertFalse(is_valid_ground(bad_ground))
        self.assertFalse(is_valid_station(bad_station))
        self.assertEqual(stations_for_ground(bad_ground), [])


class TestDistanceMatching(unittest.TestCase):
    def test_wankhede_matches_nearest_stations_by_distance(self) -> None:
        matches = stations_for_ground(WANKHEDE)
        ids = [m.station.station_id for m in matches]
        self.assertEqual(
            ids,
            [
                "st-cpcb-mumbai-colaba",
                "st-cpcb-mumbai-navy-nagar",
                "st-cpcb-mumbai-worli",
                "st-cpcb-mumbai-bkc",
            ],
        )
        distances = [m.distance_km for m in matches]
        self.assertEqual(distances, sorted(distances))
        self.assertTrue(all(d <= 25.0 for d in distances))
        # Spot-check against independent haversine computation.
        colaba = next(s for s in PILOT_STATIONS if s.station_id == ids[0])
        expected = haversine_km(
            WANKHEDE.latitude, WANKHEDE.longitude,
            colaba.latitude, colaba.longitude,
        )
        self.assertAlmostEqual(matches[0].distance_km, expected, places=6)

    def test_chinnaswamy_and_pune_coverage(self) -> None:
        chinnaswamy_ids = [
            m.station.station_id for m in stations_for_ground(CHINNASWAMY)
        ]
        self.assertEqual(
            chinnaswamy_ids,
            [
                "st-cpcb-bengaluru-city-railway",
                "st-cpcb-bengaluru-btm-layout",
            ],
        )
        pune_ids = [
            m.station.station_id for m in stations_for_ground(MCA_PUNE)
        ]
        self.assertEqual(pune_ids, ["st-cpcb-pune-transport-nagar"])

    def test_grounds_without_verified_stations_return_empty(self) -> None:
        # Kanpur, Visakhapatnam and Chennai have no verified station
        # coordinates in the pilot dataset — honest empty result.
        self.assertEqual(stations_for_ground(GREEN_PARK), [])
        vizag = next(g for g in PILOT_GROUNDS if g.ground_id == "g-aca-vdca-vizag")
        chemplast = next(
            g for g in PILOT_GROUNDS if g.ground_id == "g-chemplast-iitm"
        )
        self.assertEqual(stations_for_ground(vizag), [])
        self.assertEqual(stations_for_ground(chemplast), [])

    def test_matching_uses_distance_not_city_name(self) -> None:
        # A station labelled with a different city but physically close must
        # still match; a station in the same city but far away must not.
        near = MonitoringStation(
            "st-near", "Nearby", 18.9400, 72.8260, city="Delhi",
            verification_source="test",
        )
        far = MonitoringStation(
            "st-far", "Far", 28.6139, 77.2090, city="Mumbai",
            verification_source="test",
        )
        matches = stations_for_ground(
            WANKHEDE, stations=[near, far]
        )
        self.assertEqual([m.station.station_id for m in matches], ["st-near"])

    def test_inactive_and_invalid_stations_excluded(self) -> None:
        inactive = MonitoringStation(
            "st-inactive", "Inactive", 18.9390, 72.8260,
            is_active=False, verification_source="test",
        )
        invalid = MonitoringStation(
            "st-invalid", "Invalid", 999.0, 72.0,
            verification_source="test",
        )
        matches = stations_for_ground(
            WANKHEDE, stations=[inactive, invalid]
        )
        self.assertEqual(matches, [])

    def test_max_distance_threshold(self) -> None:
        ids = [
            m.station.station_id
            for m in stations_for_ground(WANKHEDE, max_distance_km=5.0)
        ]
        self.assertEqual(
            ids,
            ["st-cpcb-mumbai-colaba", "st-cpcb-mumbai-navy-nagar"],
        )

    def test_matching_is_deterministic(self) -> None:
        shuffled = list(reversed(PILOT_STATIONS))
        forward = [m.station.station_id for m in stations_for_ground(WANKHEDE)]
        reverse = [
            m.station.station_id
            for m in stations_for_ground(WANKHEDE, stations=shuffled)
        ]
        self.assertEqual(forward, reverse)


class TestRepositoryGroundParsing(unittest.TestCase):
    """New registry fields round-trip through DynamoDB; legacy rows default."""

    def _repo(self, items: list[dict]) -> DynamoDBRepository:
        tables = {
            "grounds": _FakeTable("ground_id", items),
            "snapshots": _FakeTable("snapshot_id"),
            "recs": _FakeTable("recommendation_id"),
        }
        return DynamoDBRepository(
            dynamodb_resource=_FakeDynamoDBResource(
                {"g": tables["grounds"], "s": tables["snapshots"], "r": tables["recs"]}
            ),
            grounds_table_name="g",
            snapshots_table_name="s",
            recommendations_table_name="r",
        )

    def test_list_grounds_parses_registry_fields_and_skips_inactive(self) -> None:
        repo = self._repo(
            [
                {
                    "ground_id": "g-new",
                    "name": "New Ground",
                    "latitude": Decimal("18.6744"),
                    "longitude": Decimal("73.7067"),
                    "city": "Pune",
                    "timezone": "Asia/Kolkata",
                    "ground_type": "STADIUM",
                    "verification_source": "test source",
                    "is_active": True,
                },
                {
                    "ground_id": "g-legacy",
                    "name": "Legacy Ground",
                    "latitude": Decimal("12.9788"),
                    "longitude": Decimal("77.5996"),
                },
                {
                    "ground_id": "g-inactive",
                    "name": "Retired Ground",
                    "latitude": Decimal("19.0"),
                    "longitude": Decimal("72.0"),
                    "is_active": False,
                },
            ]
        )
        grounds = {g.ground_id: g for g in repo.list_grounds()}
        self.assertEqual(set(grounds), {"g-new", "g-legacy"})
        self.assertEqual(grounds["g-new"].ground_type, "STADIUM")
        self.assertEqual(grounds["g-new"].verification_source, "test source")
        self.assertTrue(grounds["g-new"].is_active)
        # Legacy rows without registry fields remain valid and active.
        self.assertTrue(grounds["g-legacy"].is_active)
        self.assertIsNone(grounds["g-legacy"].ground_type)

    def test_get_ground_returns_registry_fields(self) -> None:
        repo = self._repo(
            [
                {
                    "ground_id": "g-inactive",
                    "name": "Retired",
                    "latitude": Decimal("19.0"),
                    "longitude": Decimal("72.0"),
                    "is_active": False,
                }
            ]
        )
        ground = repo.get_ground("g-inactive")
        self.assertIsNotNone(ground)
        assert ground is not None
        self.assertFalse(ground.is_active)


if __name__ == "__main__":
    unittest.main()
