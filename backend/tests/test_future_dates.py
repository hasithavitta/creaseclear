"""Tests for future practice-day forecast ingestion and API date filtering."""

import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.handlers import api, ingest_and_score
from src.models.scoring import EvidenceType, SessionType
from src.services.ingestion import run_provider_ingestion
from src.services.providers.open_meteo import build_window_forecast_inputs
from src.services.window_config import DEFAULT_PRACTICE_WINDOWS
from src.services.window_scoring import score_ground_window
from src.utils.geo import parse_utc_timestamp
from tests.test_ingestion import GROUNDS, PRACTICE_DATE, REF, _om_payload, _repo
from tests.test_lambda_integration import _FakeDynamoDBResource, _FakeTable

TOMORROW = "2026-12-21"


class TestMultiDateForecastIngestion(unittest.TestCase):
    def test_two_dates_produce_forecasts_for_both(self) -> None:
        repo, tables = _repo()
        summary = run_provider_ingestion(
            repo, GROUNDS, reference_time=REF,
            practice_dates=[PRACTICE_DATE, TOMORROW],
            observation_fetcher=lambda: [],
            forecast_fetcher=lambda g: _om_payload(50.0),
        )
        # 2 grounds x 3 windows x 2 dates
        self.assertEqual(summary.forecasts_written, 12)
        self.assertEqual(len(tables["f"].items), 12)
        self.assertIn(PRACTICE_DATE, summary.forecast_inputs_by_date)
        self.assertIn(TOMORROW, summary.forecast_inputs_by_date)
        self.assertEqual(
            len(summary.forecast_inputs_by_date[TOMORROW]), 6
        )

    def test_explicit_single_date_still_supported(self) -> None:
        repo, tables = _repo()
        summary = run_provider_ingestion(
            repo, GROUNDS, reference_time=REF,
            practice_dates=[TOMORROW],
            observation_fetcher=lambda: [],
            forecast_fetcher=lambda g: _om_payload(50.0),
        )
        self.assertEqual(summary.forecasts_written, 6)
        self.assertEqual(list(summary.forecast_inputs_by_date), [TOMORROW])


class TestFutureDayRecommendations(unittest.TestCase):
    """ingest_and_score must score every persisted forecast date."""

    def _run_ingest(self, dates):
        tables = {
            "g": _FakeTable("ground_id", [
                {"ground_id": "g-wankhede", "name": "Wankhede",
                 "latitude": 18.9389, "longitude": 72.8258}
            ]),
            "s": _FakeTable("snapshot_id"),
            "r": _FakeTable("recommendation_id"),
            "f": _FakeTable("forecast_id"),
        }
        fake_ddb = _FakeDynamoDBResource(
            {"g": tables["g"], "s": tables["s"], "r": tables["r"], "f": tables["f"]}
        )

        def fake_ingestion(**kwargs):
            from src.services.ingestion import IngestionSummary
            summary = IngestionSummary()
            payload = _om_payload(50.0)
            for d in dates:
                built = build_window_forecast_inputs(GROUNDS[0], payload, REF, [d])
                summary.forecast_inputs_by_date[d] = {
                    (gid, wid): fc for (gid, wid, _d), fc in built.items()
                }
            summary.forecast_inputs = summary.forecast_inputs_by_date[dates[0]]
            return summary

        env = {
            "GROUNDS_TABLE": "g", "STATION_SNAPSHOTS_TABLE": "s",
            "GROUND_RECOMMENDATIONS_TABLE": "r",
            "FORECAST_SNAPSHOTS_TABLE": "f",
        }
        with patch.dict(os.environ, env, clear=True), patch(
            "boto3.resource", return_value=fake_ddb
        ), patch(
            "src.services.ingestion.run_provider_ingestion",
            side_effect=fake_ingestion,
        ):
            res = ingest_and_score.ingest_and_score(
                reference_time=REF,
                use_providers=True,
                allow_simulated_windows=False,
            )
        return res, tables

    def test_recommendations_written_for_today_and_tomorrow(self) -> None:
        res, tables = self._run_ingest([PRACTICE_DATE, TOMORROW])
        # 1 ground x 3 sessions x (1 base + 2 dates x 3 windows) = 21
        self.assertEqual(res["recommendations_written"], 21)
        recs = tables["r"].items
        tomorrow_recs = [r for r in recs if r.get("practice_date") == TOMORROW]
        self.assertEqual(len(tomorrow_recs), 9)  # 3 sessions x 3 windows
        for rec in tomorrow_recs:
            self.assertEqual(rec["evidence_type"], "MODEL_FORECAST")
            self.assertEqual(rec["data_mode"], "LIVE")
            self.assertEqual(rec["aqi_standard"], "US_EPA_AQI_PM2.5")
            self.assertIsNotNone(rec["forecast_valid_until"])
            # Tomorrow's windows must still be in the future at REF.
            valid_until = parse_utc_timestamp(rec["forecast_valid_until"])
            self.assertIsNotNone(valid_until)
            assert valid_until is not None
            self.assertGreater(valid_until, REF)

    def test_tomorrow_recommendation_scores_as_forecast(self) -> None:
        # Direct scoring sanity: tomorrow's window produces a real verdict.
        repo, _ = _repo()
        ground = GROUNDS[0]
        payload = _om_payload(50.0)
        built = build_window_forecast_inputs(ground, payload, REF, [TOMORROW])
        fc = built[(ground.ground_id, "EVENING", TOMORROW)]
        result = score_ground_window(
            ground, SessionType.FULL_MATCH_SIM,
            DEFAULT_PRACTICE_WINDOWS["EVENING"],
            practice_date=TOMORROW, forecast_input=fc,
            allow_simulated=False, reference_time=REF,
        )
        self.assertEqual(result.practice_date, TOMORROW)
        self.assertEqual(result.evidence_type, EvidenceType.MODEL_FORECAST)
        self.assertIsNotNone(result.effective_aqi)
        self.assertEqual(result.aqi_standard, "US_EPA_AQI_PM2.5")


class TestApiDateFiltering(unittest.TestCase):
    def test_date_param_returns_only_that_practice_date(self) -> None:
        res, tables = TestFutureDayRecommendations()._run_ingest(
            [PRACTICE_DATE, TOMORROW]
        )
        # api.lambda_handler builds its own repository via boto3.resource;
        # point it at the same fake tables.
        names = {
            "GROUNDS_TABLE": "g", "STATION_SNAPSHOTS_TABLE": "s",
            "GROUND_RECOMMENDATIONS_TABLE": "r",
            "FORECAST_SNAPSHOTS_TABLE": "f",
        }
        # Rebuild a resource over the same underlying tables.
        fake_ddb = _FakeDynamoDBResource(
            {"g": tables["g"], "s": tables["s"], "r": tables["r"], "f": tables["f"]}
        )
        with patch.dict(os.environ, names, clear=True), patch(
            "boto3.resource", return_value=fake_ddb
        ), patch.object(api, "RECOMMENDATION_MAX_AGE_HOURS", 100000.0):
            response = api.lambda_handler(
                {
                    "requestContext": {"http": {"method": "GET"}},
                    "rawPath": "/recommendations",
                    "queryStringParameters": {
                        "session": "bowling",
                        "date": TOMORROW,
                    },
                },
                None,
            )
        self.assertEqual(response["statusCode"], 200)
        body = json.loads(response["body"])
        self.assertEqual(body["filters"]["date"], TOMORROW)
        self.assertEqual(body["count"], 3)  # 1 ground x 3 windows
        for rec in body["recommendations"]:
            self.assertEqual(rec["practice_date"], TOMORROW)
            self.assertEqual(rec["evidence_type"], "MODEL_FORECAST")

    def test_expired_window_never_eligible_via_api(self) -> None:
        # Even with date filter, read-time freshness invalidates records
        # whose forecast validity has already ended.
        _, tables = TestFutureDayRecommendations()._run_ingest([PRACTICE_DATE])
        fake_ddb = _FakeDynamoDBResource(
            {"g": tables["g"], "s": tables["s"], "r": tables["r"], "f": tables["f"]}
        )
        names = {
            "GROUNDS_TABLE": "g", "STATION_SNAPSHOTS_TABLE": "s",
            "GROUND_RECOMMENDATIONS_TABLE": "r",
            "FORECAST_SNAPSHOTS_TABLE": "f",
        }
        # 'now' far past all window ends -> everything UNVERIFIED.
        with patch.dict(os.environ, names, clear=True), patch(
            "boto3.resource", return_value=fake_ddb
        ), patch.object(api, "RECOMMENDATION_MAX_AGE_HOURS", 0.0):
            response = api.lambda_handler(
                {
                    "requestContext": {"http": {"method": "GET"}},
                    "rawPath": "/recommendations",
                    "queryStringParameters": {
                        "session": "bowling", "date": PRACTICE_DATE,
                    },
                },
                None,
            )
        body = json.loads(response["body"])
        window_recs = [r for r in body["recommendations"] if r.get("window_id")]
        self.assertTrue(window_recs)
        for rec in window_recs:
            self.assertEqual(rec["verdict"], "UNVERIFIED")
            self.assertIn("STALE_DATA", rec["flags"])
            self.assertIsNone(rec["effective_aqi"])


if __name__ == "__main__":
    unittest.main()
