"""Regression tests for the pre-deployment hardening pass."""

import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.handlers import ingest_and_score
from src.models.scoring import EvidenceType, Ground, SessionType
from src.services.dynamodb_repository import DynamoDBRepository
from src.services.ground_seed import ground_item, seed_pilot_grounds
from src.services.providers import open_meteo
from src.services.registry import PILOT_GROUNDS
from src.services.window_config import DEFAULT_PRACTICE_WINDOWS
from src.services.window_scoring import ForecastWindowInput, score_ground_window
from tests.test_ingestion import PRACTICE_DATE, REF, _om_payload
from tests.test_lambda_integration import _FakeDynamoDBResource, _FakeTable

GROUND = Ground("g-wankhede", "Wankhede", 18.9389, 72.8258, "Mumbai", "Asia/Kolkata")


class TestCamsProvenance(unittest.TestCase):
    def _inputs(self):
        return open_meteo.build_window_forecast_inputs(
            GROUND, _om_payload(50.0), REF, [PRACTICE_DATE]
        )

    def test_issue_time_never_faked_as_retrieval(self) -> None:
        for forecast in self._inputs().values():
            # Open-Meteo does not expose CAMS init time -> issued_at must
            # stay None; retrieval time is preserved separately.
            self.assertIsNone(forecast.issued_at)
            self.assertIsNone(forecast.forecast_generated_at)
            self.assertEqual(forecast.retrieved_at, "2026-12-20T10:00:00Z")
            self.assertEqual(forecast.vintage_at, "2026-12-20T10:00:00Z")

    def test_retrieval_age_policy_applied(self) -> None:
        forecast = next(iter(self._inputs().values()))
        self.assertEqual(
            forecast.max_issue_age_hours, open_meteo.OPEN_METEO_MAX_ISSUE_AGE_HOURS
        )
        self.assertEqual(open_meteo.OPEN_METEO_MAX_ISSUE_AGE_HOURS, 12.0)

    def test_scored_result_uses_retrieval_vintage(self) -> None:
        forecast = next(iter(self._inputs().values()))
        result = score_ground_window(
            GROUND, SessionType.LIGHT_DRILLS,
            DEFAULT_PRACTICE_WINDOWS["EVENING"],
            practice_date=PRACTICE_DATE, forecast_input=forecast,
            allow_simulated=False, reference_time=REF,
        )
        self.assertEqual(result.evidence_type, EvidenceType.MODEL_FORECAST)
        self.assertEqual(result.source_timestamp, "2026-12-20T10:00:00Z")
        self.assertIn("retrieved", result.explanation or "")
        self.assertIn("model issue time unavailable", result.explanation or "")
        self.assertIsNotNone(result.forecast_valid_from)
        self.assertIsNotNone(result.forecast_valid_until)

    def test_true_issue_time_still_preferred(self) -> None:
        forecast = ForecastWindowInput(
            stations=[], provider="TestProvider",
            issued_at="2026-12-20T08:00:00Z",
            retrieved_at="2026-12-20T10:00:00Z",
        )
        self.assertEqual(forecast.vintage_at, "2026-12-20T08:00:00Z")


class TestAqiStandardLabelling(unittest.TestCase):
    def test_forecast_carries_us_epa_label(self) -> None:
        forecast = next(
            iter(
                open_meteo.build_window_forecast_inputs(
                    GROUND, _om_payload(50.0), REF, [PRACTICE_DATE]
                ).values()
            )
        )
        self.assertEqual(forecast.aqi_standard, "US_EPA_AQI_PM2.5")
        result = score_ground_window(
            GROUND, SessionType.LIGHT_DRILLS,
            DEFAULT_PRACTICE_WINDOWS["EVENING"],
            practice_date=PRACTICE_DATE, forecast_input=forecast,
            allow_simulated=False, reference_time=REF,
        )
        payload = result.to_dict()
        self.assertEqual(payload["aqi_standard"], "US_EPA_AQI_PM2.5")
        self.assertIn("US_EPA_AQI_PM2.5", result.explanation or "")
        self.assertNotIn("CPCB", payload["aqi_standard"] or "")

    def test_observation_results_have_no_forecast_standard(self) -> None:
        # Observation evidence does not inherit the forecast AQI standard.
        from src.models.scoring import ScoringResult, SessionType as ST
        result = ScoringResult(
            ground_id="g", session_type=ST.LIGHT_DRILLS,
            estimated_aqi=10.0, effective_aqi=10.0,
            confidence=__import__("src.models.scoring", fromlist=["ConfidenceLevel"]).ConfidenceLevel.HIGH,
            confidence_percentage=90.0,
            verdict=__import__("src.models.scoring", fromlist=["Verdict"]).Verdict.GO,
            flags=(), contributing_stations=(), generated_at="2026-12-20T10:00:00Z",
        )
        self.assertIsNone(result.to_dict()["aqi_standard"])


class TestProviderEnablement(unittest.TestCase):
    def _tables(self):
        tables = {
            "g": _FakeTable("ground_id", [
                {"ground_id": "g-wankhede", "name": "W", "latitude": 18.9,
                 "longitude": 72.8}
            ]),
            "s": _FakeTable("snapshot_id"),
            "r": _FakeTable("recommendation_id"),
            "f": _FakeTable("forecast_id"),
        }
        return tables, _FakeDynamoDBResource(tables)

    def test_env_flag_enables_provider_ingestion(self) -> None:
        tables, fake_ddb = self._tables()
        env = {
            "GROUNDS_TABLE": "g", "STATION_SNAPSHOTS_TABLE": "s",
            "GROUND_RECOMMENDATIONS_TABLE": "r",
            "FORECAST_SNAPSHOTS_TABLE": "f",
            "PROVIDER_INGESTION_ENABLED": "true",
        }
        called = {}

        def fake_run(**kwargs):
            called["yes"] = True
            from src.services.ingestion import IngestionSummary
            return IngestionSummary()

        with patch.dict(os.environ, env, clear=True), patch(
            "boto3.resource", return_value=fake_ddb
        ), patch(
            "src.services.ingestion.run_provider_ingestion", side_effect=fake_run
        ):
            res = ingest_and_score.lambda_handler(
                {"reference_time": "2026-12-20T10:00:00Z"}, None
            )
        self.assertEqual(res["statusCode"], 200)
        self.assertTrue(called.get("yes"))
        body = __import__("json").loads(res["body"])
        self.assertIn("provider_ingestion", body)

    def test_env_flag_off_by_default(self) -> None:
        tables, fake_ddb = self._tables()
        env = {
            "GROUNDS_TABLE": "g", "STATION_SNAPSHOTS_TABLE": "s",
            "GROUND_RECOMMENDATIONS_TABLE": "r",
            "FORECAST_SNAPSHOTS_TABLE": "f",
        }
        called = {}

        def fake_run(**kwargs):
            called["yes"] = True
            from src.services.ingestion import IngestionSummary
            return IngestionSummary()

        with patch.dict(os.environ, env, clear=True), patch(
            "boto3.resource", return_value=fake_ddb
        ), patch(
            "src.services.ingestion.run_provider_ingestion", side_effect=fake_run
        ):
            res = ingest_and_score.lambda_handler(
                {"reference_time": "2026-12-20T10:00:00Z"}, None
            )
        self.assertEqual(res["statusCode"], 200)
        self.assertNotIn("yes", called)

    def test_event_flag_overrides_env(self) -> None:
        tables, fake_ddb = self._tables()
        env = {
            "GROUNDS_TABLE": "g", "STATION_SNAPSHOTS_TABLE": "s",
            "GROUND_RECOMMENDATIONS_TABLE": "r",
            "FORECAST_SNAPSHOTS_TABLE": "f",
            "PROVIDER_INGESTION_ENABLED": "false",
        }
        called = {}

        def fake_run(**kwargs):
            called["yes"] = True
            from src.services.ingestion import IngestionSummary
            return IngestionSummary()

        with patch.dict(os.environ, env, clear=True), patch(
            "boto3.resource", return_value=fake_ddb
        ), patch(
            "src.services.ingestion.run_provider_ingestion", side_effect=fake_run
        ):
            res = ingest_and_score.lambda_handler(
                {"reference_time": "2026-12-20T10:00:00Z",
                 "use_providers": True}, None
            )
        self.assertTrue(called.get("yes"))


class TestGroundSeeding(unittest.TestCase):
    def test_seed_inserts_once_and_never_overwrites(self) -> None:
        table = _FakeTable("ground_id")
        first = seed_pilot_grounds(table, grounds=PILOT_GROUNDS[:2])
        self.assertEqual(first["inserted"], 2)
        self.assertEqual(len(table.items), 2)
        # Operator edit must survive re-seed.
        table.items[0]["name"] = "Operator Edit"
        second = seed_pilot_grounds(table, grounds=PILOT_GROUNDS[:2])
        self.assertEqual(second["inserted"], 0)
        self.assertEqual(second["skipped"], 2)
        self.assertEqual(table.items[0]["name"], "Operator Edit")

    def test_seed_item_preserves_provenance(self) -> None:
        item = ground_item(PILOT_GROUNDS[0])
        self.assertEqual(item["ground_id"], "g-wankhede")
        self.assertEqual(item["ground_type"], "STADIUM")
        self.assertTrue(item["verification_source"])
        self.assertTrue(item["is_active"])
        self.assertEqual(item["timezone"], "Asia/Kolkata")

    def test_inactive_or_unverified_never_seeded(self) -> None:
        from src.models.scoring import Ground
        bad = Ground("g-x", "X", 19.0, 72.0, is_active=False)
        unsourced = Ground("g-y", "Y", 19.0, 72.0, verification_source=None)
        table = _FakeTable("ground_id")
        result = seed_pilot_grounds(table, grounds=[bad, unsourced])
        self.assertEqual(result["inserted"], 0)
        self.assertEqual(len(table.items), 0)


if __name__ == "__main__":
    unittest.main()
