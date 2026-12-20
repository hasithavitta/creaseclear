"""Integration tests for Lambda handlers using an in-memory DynamoDB mock."""

from decimal import Decimal
import json
import os
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    import boto3  # noqa: F401
except ModuleNotFoundError:
    class _KeyEq:
        def __init__(self, name: str, value: object) -> None:
            self.name = name
            self.value = value

    class _KeyBuilder:
        def __init__(self, name: str) -> None:
            self.name = name

        def eq(self, value: object) -> _KeyEq:
            return _KeyEq(self.name, value)

    _boto3_mod = types.ModuleType("boto3")
    _boto3_mod.resource = lambda *args, **kwargs: None  # type: ignore[attr-defined]
    _ddb_mod = types.ModuleType("boto3.dynamodb")
    _cond_mod = types.ModuleType("boto3.dynamodb.conditions")
    _cond_mod.Key = _KeyBuilder  # type: ignore[attr-defined]
    sys.modules["boto3"] = _boto3_mod
    sys.modules["boto3.dynamodb"] = _ddb_mod
    sys.modules["boto3.dynamodb.conditions"] = _cond_mod

from src.handlers import api, ingest_and_score
from src.models.scoring import SessionType
from src.services.session_mapping import resolve_session_type


def _assert_no_raw_floats(value: object) -> None:
    """Ensure no raw Python floats are written to DynamoDB (must be Decimal)."""
    if isinstance(value, float):
        raise AssertionError(f"Raw float {value!r} cannot be stored in DynamoDB.")
    if isinstance(value, dict):
        for v in value.values():
            _assert_no_raw_floats(v)
    elif isinstance(value, list):
        for item in value:
            _assert_no_raw_floats(item)


class _FakeTable:
    """In-memory DynamoDB table mock supporting scan, get_item, put_item, and query."""

    def __init__(self, key_name: str, items: list[dict] | None = None) -> None:
        self.key_name = key_name
        self.items: list[dict] = list(items or [])

    def scan(self, **kwargs: object) -> dict:
        return {"Items": [dict(item) for item in self.items]}

    def get_item(self, Key: dict) -> dict:
        target = Key[self.key_name]
        for item in self.items:
            if item.get(self.key_name) == target:
                return {"Item": dict(item)}
        return {}

    def put_item(self, Item: dict) -> dict:
        _assert_no_raw_floats(Item)
        key_val = Item[self.key_name]
        for idx, existing in enumerate(self.items):
            if existing.get(self.key_name) == key_val:
                self.items[idx] = dict(Item)
                return {"ResponseMetadata": {"HTTPStatusCode": 200}}
        self.items.append(dict(Item))
        return {"ResponseMetadata": {"HTTPStatusCode": 200}}

    def query(self, **kwargs: object) -> dict:
        index_name = kwargs.get("IndexName")
        expr = kwargs.get("KeyConditionExpression")
        # Support both boto3 Key().eq() expressions and the local _KeyEq stub.
        if expr is not None and hasattr(expr, "name") and hasattr(expr, "value"):
            attr_name = expr.name
            attr_value = expr.value
        elif expr is not None and hasattr(expr, "get_expression"):
            expr_dict = expr.get_expression()
            attr_name = expr_dict["values"][0].name
            attr_value = expr_dict["values"][1]
        elif index_name == "ground-observed-index":
            attr_name = "ground_id"
            attr_value = None
        elif index_name == "session-generated-index":
            attr_name = "session_type"
            attr_value = None
        else:
            return {"Items": []}

        matched = [
            dict(item) for item in self.items if item.get(attr_name) == attr_value
        ]
        return {"Items": matched}


class _FakeDynamoDBResource:
    """In-memory DynamoDB resource mapping table names to _FakeTable instances."""

    def __init__(self, tables: dict[str, _FakeTable]) -> None:
        self._tables = tables

    def Table(self, name: str) -> _FakeTable:
        return self._tables[name]


class TestLambdaIntegration(unittest.TestCase):
    """End-to-end handler tests with mocked DynamoDB tables."""

    def setUp(self) -> None:
        self.env_patch = patch.dict(
            os.environ,
            {
                "GROUNDS_TABLE": "creaseclear-grounds",
                "STATION_SNAPSHOTS_TABLE": "creaseclear-snapshots",
                "GROUND_RECOMMENDATIONS_TABLE": "creaseclear-recommendations",
            },
        )
        self.env_patch.start()
        # Fixture records use a fixed generated_at; keep the read-time
        # freshness gate from invalidating them regardless of wall-clock time.
        self.age_patch = patch.object(api, "RECOMMENDATION_MAX_AGE_HOURS", 100000.0)
        self.age_patch.start()

        self.grounds_table = _FakeTable(
            "ground_id",
            [
                {
                    "ground_id": "g-alpha",
                    "name": "Alpha Oval",
                    "city": "Mumbai",
                    "latitude": Decimal("18.9389"),
                    "longitude": Decimal("72.8258"),
                },
                {
                    "ground_id": "g-beta",
                    "name": "Beta Park",
                    "city": "Bengaluru",
                    "latitude": Decimal("12.9788"),
                    "longitude": Decimal("77.5996"),
                },
            ],
        )
        self.snapshots_table = _FakeTable(
            "snapshot_id",
            [
                # g-alpha has a single very fresh, very close station (AQI 60 -> GO, HIGH).
                {
                    "snapshot_id": "snap-a1",
                    "ground_id": "g-alpha",
                    "station_id": "st-alpha-near",
                    "latitude": Decimal("18.9390"),
                    "longitude": Decimal("72.8259"),
                    "aqi": Decimal("60.0"),
                    "observed_at": "2026-12-20T09:50:00Z",
                },
                # g-beta has two fresh stations (AQI 115 -> CAUTION for FULL_MATCH_SIM).
                {
                    "snapshot_id": "snap-b1",
                    "ground_id": "g-beta",
                    "station_id": "st-beta-1",
                    "latitude": Decimal("12.9788"),
                    "longitude": Decimal("77.5996"),
                    "aqi": Decimal("115.0"),
                    "observed_at": "2026-12-20T09:45:00Z",
                },
                {
                    "snapshot_id": "snap-b2",
                    "ground_id": "g-beta",
                    "station_id": "st-beta-2",
                    "latitude": Decimal("12.9820"),
                    "longitude": Decimal("77.6020"),
                    "aqi": Decimal("115.0"),
                    "observed_at": "2026-12-20T09:45:00Z",
                },
            ],
        )
        self.recommendations_table = _FakeTable("recommendation_id")

        self.fake_ddb = _FakeDynamoDBResource(
            {
                "creaseclear-grounds": self.grounds_table,
                "creaseclear-snapshots": self.snapshots_table,
                "creaseclear-recommendations": self.recommendations_table,
            }
        )

    def tearDown(self) -> None:
        self.env_patch.stop()
        self.age_patch.stop()

    def test_ingest_and_score_persists_all_sessions_with_provenance(self) -> None:
        with patch("boto3.resource", return_value=self.fake_ddb):
            response = ingest_and_score.lambda_handler(
                {"reference_time": "2026-12-20T10:00:00Z"}, None
            )

        self.assertEqual(response["statusCode"], 200)
        body = json.loads(response["body"])
        self.assertEqual(body["processed_grounds"], 2)
        self.assertEqual(body["recommendations_written"], 6)
        self.assertEqual(len(self.recommendations_table.items), 6)

        alpha_rec = self.recommendations_table.get_item(
            Key={"recommendation_id": "g-alpha#FULL_MATCH_SIM"}
        )["Item"]
        self.assertEqual(alpha_rec["verdict"], "GO")
        self.assertEqual(alpha_rec["generated_at"], "2026-12-20T10:00:00Z")
        self.assertEqual(len(alpha_rec["contributing_stations"]), 1)
        self.assertEqual(
            alpha_rec["contributing_stations"][0]["station_id"], "st-alpha-near"
        )

    def test_ingest_and_score_empty_grounds_table(self) -> None:
        self.grounds_table.items.clear()
        with patch("boto3.resource", return_value=self.fake_ddb):
            response = ingest_and_score.lambda_handler(
                {"reference_time": "2026-12-20T10:00:00Z"}, None
            )

        self.assertEqual(response["statusCode"], 200)
        body = json.loads(response["body"])
        self.assertEqual(body["processed_grounds"], 0)
        self.assertEqual(body["recommendations_written"], 0)

    def test_api_get_recommendations_all_sessions_and_empty_state(self) -> None:
        with patch("boto3.resource", return_value=self.fake_ddb):
            # Empty recommendations table returns 200 with empty list.
            empty_res = api.lambda_handler(
                {
                    "requestContext": {"http": {"method": "GET"}},
                    "rawPath": "/recommendations",
                    "queryStringParameters": {"session": "bowling"},
                },
                None,
            )
            self.assertEqual(empty_res["statusCode"], 200)
            self.assertEqual(json.loads(empty_res["body"])["count"], 0)

            # Populate recommendations via ingest_and_score.
            ingest_and_score.lambda_handler(
                {"reference_time": "2026-12-20T10:00:00Z"}, None
            )

            for session_alias, expected_type in [
                ("match", "FULL_MATCH_SIM"),
                ("full_match_sim", "FULL_MATCH_SIM"),
                ("bowling", "HIGH_INTENSITY"),
                ("high_intensity", "HIGH_INTENSITY"),
                ("conditioning", "HIGH_INTENSITY"),
                ("fielding", "LIGHT_DRILLS"),
                ("light_drills", "LIGHT_DRILLS"),
                ("light", "LIGHT_DRILLS"),
                ("recovery", "LIGHT_DRILLS"),
            ]:
                res = api.lambda_handler(
                    {
                        "requestContext": {"http": {"method": "GET"}},
                        "rawPath": "/recommendations",
                        "queryStringParameters": {"session": session_alias},
                    },
                    None,
                )
                self.assertEqual(res["statusCode"], 200)
                payload = json.loads(res["body"])
                self.assertEqual(payload["session_type"], expected_type)
                self.assertEqual(payload["count"], 2)
                first = payload["recommendations"][0]
                self.assertEqual(first["rank"], 1)
                self.assertIn("estimated_aqi", first)
                self.assertIn("confidence_penalty", first)
                self.assertIn("effective_aqi", first)
                self.assertIn("flags", first)
                self.assertIn("explanation", first)

            bad_res = api.lambda_handler(
                {
                    "requestContext": {"http": {"method": "GET"}},
                    "rawPath": "/recommendations",
                    "queryStringParameters": {"session": "unknown_mode"},
                },
                None,
            )
            self.assertEqual(bad_res["statusCode"], 400)

    def test_session_mapping_all_aliases_and_demo_consistency(self) -> None:
        expected_map = {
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
        for alias, expected in expected_map.items():
            self.assertEqual(resolve_session_type(alias), expected)
            self.assertEqual(resolve_session_type(alias.upper()), expected)

        with patch("boto3.resource", return_value=self.fake_ddb):
            res = api.lambda_handler(
                {
                    "requestContext": {"http": {"method": "POST"}},
                    "rawPath": "/demo/stale-station",
                    "body": json.dumps(
                        {
                            "ground_id": "g-alpha",
                            "session": "fielding",
                            "reference_time": "2026-12-20T10:00:00Z",
                        }
                    ),
                },
                None,
            )
        self.assertEqual(res["statusCode"], 200)
        self.assertEqual(json.loads(res["body"])["session_type"], "LIGHT_DRILLS")

    def test_demo_stale_station_single_station_returns_null_aqi(self) -> None:
        original_snapshots = [dict(item) for item in self.snapshots_table.items]

        with patch("boto3.resource", return_value=self.fake_ddb):
            res = api.lambda_handler(
                {
                    "requestContext": {"http": {"method": "POST"}},
                    "rawPath": "/demo/stale-station",
                    "body": json.dumps(
                        {
                            "ground_id": "g-alpha",
                            "session": "bowling",
                            "reference_time": "2026-12-20T10:00:00Z",
                        }
                    ),
                },
                None,
            )

        self.assertEqual(res["statusCode"], 200)
        payload = json.loads(res["body"])

        self.assertTrue(payload["simulated"])
        self.assertEqual(
            payload["affected_station"]["station_id"], "st-alpha-near"
        )
        self.assertEqual(payload["affected_station"]["simulated_age_hours"], 4.5)

        self.assertEqual(payload["before"]["verdict"], "GO")
        self.assertEqual(payload["before"]["estimated_aqi"], 60.0)
        self.assertEqual(payload["before"]["confidence_penalty"], 0.0)
        self.assertEqual(payload["before"]["effective_aqi"], 60.0)
        self.assertEqual(payload["before"]["rank"], 1)

        # Single station became stale -> no current AQI estimate.
        self.assertIsNone(payload["after"]["estimated_aqi"])
        self.assertIsNone(payload["after"]["confidence_penalty"])
        self.assertIsNone(payload["after"]["effective_aqi"])
        self.assertEqual(payload["after"]["previous_estimated_aqi"], 60.0)
        self.assertIn("stale_data_label", payload["after"])
        self.assertEqual(payload["after"]["confidence"], "LOW")
        self.assertEqual(payload["after"]["verdict"], "UNVERIFIED")
        self.assertIn("STALE_DATA", payload["after"]["flags"])
        self.assertEqual(payload["after"]["rank"], 2)

        # Original DynamoDB snapshots remain completely unchanged.
        self.assertEqual(self.snapshots_table.items, original_snapshots)

    def test_demo_stale_station_multiple_stations_recalculates_from_fresh(self) -> None:
        # Add a second fresh station to g-alpha with AQI 95.0.
        self.snapshots_table.items.append(
            {
                "snapshot_id": "snap-a2",
                "ground_id": "g-alpha",
                "station_id": "st-alpha-backup",
                "latitude": Decimal("18.9500"),
                "longitude": Decimal("72.8350"),
                "aqi": Decimal("95.0"),
                "observed_at": "2026-12-20T09:40:00Z",
            }
        )
        original_snapshots = [dict(item) for item in self.snapshots_table.items]

        with patch("boto3.resource", return_value=self.fake_ddb):
            res = api.lambda_handler(
                {
                    "requestContext": {"http": {"method": "POST"}},
                    "rawPath": "/demo/stale-station",
                    "body": json.dumps(
                        {
                            "ground_id": "g-alpha",
                            "session": "bowling",
                            "reference_time": "2026-12-20T10:00:00Z",
                        }
                    ),
                },
                None,
            )

        self.assertEqual(res["statusCode"], 200)
        payload = json.loads(res["body"])
        self.assertEqual(
            payload["affected_station"]["station_id"], "st-alpha-near"
        )
        # Recalculated purely from st-alpha-backup (AQI 95.0).
        self.assertEqual(payload["after"]["estimated_aqi"], 95.0)
        self.assertEqual(payload["after"]["effective_aqi"], 95.0)
        self.assertEqual(payload["after"]["verdict"], "GO")
        self.assertEqual(self.snapshots_table.items, original_snapshots)

    def test_demo_stale_station_all_stations_stale_returns_null_aqi(self) -> None:
        # Add a second station to g-alpha that is already stale (4.0h old).
        self.snapshots_table.items.append(
            {
                "snapshot_id": "snap-a2-stale",
                "ground_id": "g-alpha",
                "station_id": "st-alpha-old",
                "latitude": Decimal("18.9500"),
                "longitude": Decimal("72.8350"),
                "aqi": Decimal("95.0"),
                "observed_at": "2026-12-20T06:00:00Z",
            }
        )
        original_snapshots = [dict(item) for item in self.snapshots_table.items]

        with patch("boto3.resource", return_value=self.fake_ddb):
            res = api.lambda_handler(
                {
                    "requestContext": {"http": {"method": "POST"}},
                    "rawPath": "/demo/stale-station",
                    "body": json.dumps(
                        {
                            "ground_id": "g-alpha",
                            "session": "match",
                            "reference_time": "2026-12-20T10:00:00Z",
                        }
                    ),
                },
                None,
            )

        self.assertEqual(res["statusCode"], 200)
        payload = json.loads(res["body"])
        self.assertIsNone(payload["after"]["estimated_aqi"])
        self.assertIsNone(payload["after"]["effective_aqi"])
        self.assertEqual(payload["after"]["confidence"], "LOW")
        self.assertEqual(payload["after"]["verdict"], "UNVERIFIED")
        self.assertIn("STALE_DATA", payload["after"]["flags"])
        self.assertEqual(self.snapshots_table.items, original_snapshots)

    def test_empty_station_data_handled_safely_in_ingest_and_demo(self) -> None:
        self.snapshots_table.items.clear()
        with patch("boto3.resource", return_value=self.fake_ddb):
            ingest_res = ingest_and_score.lambda_handler(
                {"reference_time": "2026-12-20T10:00:00Z"}, None
            )
            self.assertEqual(ingest_res["statusCode"], 200)

            rec_res = api.lambda_handler(
                {
                    "requestContext": {"http": {"method": "GET"}},
                    "rawPath": "/recommendations",
                    "queryStringParameters": {"session": "bowling"},
                },
                None,
            )
            self.assertEqual(rec_res["statusCode"], 200)
            rec_body = json.loads(rec_res["body"])
            self.assertEqual(rec_body["count"], 2)
            self.assertIsNone(rec_body["recommendations"][0]["estimated_aqi"])
            self.assertEqual(rec_body["recommendations"][0]["verdict"], "UNVERIFIED")

            demo_res = api.lambda_handler(
                {
                    "requestContext": {"http": {"method": "POST"}},
                    "rawPath": "/demo/stale-station",
                    "body": json.dumps({"ground_id": "g-alpha"}),
                },
                None,
            )
            self.assertEqual(demo_res["statusCode"], 422)

    def test_api_demo_stale_station_error_handling(self) -> None:
        with patch("boto3.resource", return_value=self.fake_ddb):
            missing_ground = api.lambda_handler(
                {
                    "requestContext": {"http": {"method": "POST"}},
                    "rawPath": "/demo/stale-station",
                    "body": json.dumps({"ground_id": "non-existent"}),
                },
                None,
            )
            self.assertEqual(missing_ground["statusCode"], 404)

            invalid_json = api.lambda_handler(
                {
                    "requestContext": {"http": {"method": "POST"}},
                    "rawPath": "/demo/stale-station",
                    "body": "{not-valid-json",
                },
                None,
            )
            self.assertEqual(invalid_json["statusCode"], 400)


if __name__ == "__main__":
    unittest.main()
