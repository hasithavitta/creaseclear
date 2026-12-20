"""Unit and integration tests for Step 2.2 time-window practice recommendations."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests.test_lambda_integration import _FakeDynamoDBResource, _FakeTable

from src.handlers import api, ingest_and_score
from src.models.scoring import (
    ConfidenceLevel,
    DataMode,
    Ground,
    ScoringFlag,
    ScoringResult,
    SessionType,
    StationReading,
    Verdict,
)
from src.services.dynamodb_repository import DynamoDBRepository
from src.services.session_ranking import rank_grounds
from src.services.window_config import (
    DEFAULT_GROUND_TIMEZONE,
    DEFAULT_PRACTICE_WINDOWS,
    compute_window_bounds,
    resolve_ground_timezone,
    resolve_practice_date,
    resolve_window,
)
from src.services.window_scoring import (
    ForecastWindowInput,
    build_recommendation_id,
    score_ground_window,
    score_windows,
    summarize_window_rankings,
)

REF_TIME = datetime(2026, 12, 20, 4, 0, 0, tzinfo=timezone.utc)


class TestWindowConfig(unittest.TestCase):
    """Tests for practice window configuration, dates, and timezones."""

    def test_default_windows_and_bounds(self) -> None:
        self.assertEqual(
            set(DEFAULT_PRACTICE_WINDOWS.keys()),
            {"EARLY_MORNING", "MORNING", "EVENING"},
        )
        early = resolve_window("early_morning")
        self.assertEqual((early.start_time, early.end_time), ("06:00", "08:00"))

        morning = resolve_window("MORNING")
        self.assertEqual((morning.start_time, morning.end_time), ("08:00", "10:00"))

        evening = resolve_window("EVENING")
        self.assertEqual((evening.start_time, evening.end_time), ("16:00", "18:00"))

        start_iso, end_iso = compute_window_bounds(
            "2026-12-21", early, "Asia/Kolkata"
        )
        self.assertEqual(start_iso, "2026-12-21T06:00:00+05:30")
        self.assertEqual(end_iso, "2026-12-21T08:00:00+05:30")

    def test_invalid_window_and_timezone_and_date_raise(self) -> None:
        with self.assertRaises(ValueError):
            resolve_window("MIDNIGHT")
        with self.assertRaises(ValueError):
            resolve_ground_timezone("Invalid/Zone")
        with self.assertRaises(ValueError):
            resolve_practice_date("2026-13-45", DEFAULT_GROUND_TIMEZONE)

    def test_ground_timezone_and_default_fallback(self) -> None:
        self.assertEqual(resolve_ground_timezone(None), "Asia/Kolkata")
        self.assertEqual(resolve_ground_timezone("Europe/London"), "Europe/London")
        # 2026-12-20T22:30:00Z is 2026-12-21 in Asia/Kolkata (+05:30),
        # but still 2026-12-20 in Europe/London (UTC).
        late_utc = datetime(2026, 12, 20, 22, 30, 0, tzinfo=timezone.utc)
        self.assertEqual(
            resolve_practice_date(None, "Asia/Kolkata", late_utc), "2026-12-21"
        )
        self.assertEqual(
            resolve_practice_date(None, "Europe/London", late_utc), "2026-12-20"
        )


class TestWindowScoringAndProvenance(unittest.TestCase):
    """Tests for multi-ground/window scoring, provenance, and ranking."""

    def setUp(self) -> None:
        self.ground_a = Ground("g-alpha", "Alpha", 18.9389, 72.8258, "Mumbai")
        self.ground_b = Ground(
            "g-beta", "Beta", 12.9788, 77.5996, "Bengaluru", timezone="Asia/Kolkata"
        )

    def test_multiple_grounds_windows_and_sessions_unique_ids(self) -> None:
        for session_type in SessionType:
            ranked = score_windows(
                grounds=[self.ground_a, self.ground_b],
                session_type=session_type,
                practice_date="2026-12-21",
                allow_simulated=True,
                reference_time=REF_TIME,
            )
            self.assertEqual(len(ranked), 6)
            rec_ids = {item.result.recommendation_id for item in ranked}
            self.assertEqual(len(rec_ids), 6)
            for item in ranked:
                self.assertEqual(item.result.data_mode, DataMode.SIMULATED)
                self.assertEqual(item.result.practice_date, "2026-12-21")
                self.assertIsNotNone(item.result.confidence_penalty)
                self.assertIsNotNone(item.result.effective_aqi)

    def test_simulated_scenarios_are_reproducible(self) -> None:
        r1 = score_windows(
            [self.ground_a],
            SessionType.HIGH_INTENSITY,
            practice_date="2026-12-21",
            reference_time=REF_TIME,
        )
        r2 = score_windows(
            [self.ground_a],
            SessionType.HIGH_INTENSITY,
            practice_date="2026-12-21",
            reference_time=REF_TIME,
        )
        self.assertEqual(
            [(x.result.window_id, x.result.effective_aqi) for x in r1],
            [(x.result.window_id, x.result.effective_aqi) for x in r2],
        )

    def test_live_and_cached_and_missing_forecast_provenance(self) -> None:
        window = DEFAULT_PRACTICE_WINDOWS["EARLY_MORNING"]
        fresh_stations = [
            StationReading("f1", 18.9389, 72.8258, 70.0, "2026-12-20T03:45:00Z"),
            StationReading("f2", 18.9420, 72.8290, 74.0, "2026-12-20T03:45:00Z"),
        ]

        live_res = score_ground_window(
            ground=self.ground_a,
            session_type=SessionType.HIGH_INTENSITY,
            window=window,
            practice_date="2026-12-21",
            forecast_input=ForecastWindowInput(
                stations=fresh_stations,
                provider="openaq-forecast",
                forecast_generated_at="2026-12-20T03:45:00Z",
                is_cached=False,
            ),
            allow_simulated=False,
            reference_time=REF_TIME,
        )
        self.assertEqual(live_res.data_mode, DataMode.LIVE)
        self.assertEqual(live_res.source_provider, "openaq-forecast")
        self.assertEqual(live_res.verdict, Verdict.GO)

        cached_res = score_ground_window(
            ground=self.ground_a,
            session_type=SessionType.HIGH_INTENSITY,
            window=window,
            practice_date="2026-12-21",
            forecast_input=ForecastWindowInput(
                stations=fresh_stations,
                provider="openaq-forecast",
                forecast_generated_at="2026-12-20T03:45:00Z",
                is_cached=True,
            ),
            allow_simulated=False,
            reference_time=REF_TIME,
        )
        self.assertEqual(cached_res.data_mode, DataMode.CACHED)

        # No forecast and allow_simulated=False -> UNVERIFIED, never fabricated LIVE.
        no_forecast_res = score_ground_window(
            ground=self.ground_a,
            session_type=SessionType.HIGH_INTENSITY,
            window=window,
            practice_date="2026-12-21",
            forecast_input=None,
            allow_simulated=False,
            reference_time=REF_TIME,
        )
        self.assertEqual(no_forecast_res.verdict, Verdict.UNVERIFIED)
        self.assertIsNone(no_forecast_res.estimated_aqi)
        self.assertIsNone(no_forecast_res.effective_aqi)
        self.assertIn(ScoringFlag.NO_VALID_DATA, no_forecast_res.flags)

    def test_future_forecast_uses_issued_at_and_stale_forecast_blocked(self) -> None:
        window = DEFAULT_PRACTICE_WINDOWS["EARLY_MORNING"]
        # Station readings carry future target-window timestamps, but issued_at is fresh.
        future_target_stations = [
            StationReading("f1", 18.9389, 72.8258, 70.0, "2026-12-21T06:00:00+05:30"),
            StationReading("f2", 18.9420, 72.8290, 74.0, "2026-12-21T06:00:00+05:30"),
        ]

        fresh_forecast = score_ground_window(
            ground=self.ground_a,
            session_type=SessionType.HIGH_INTENSITY,
            window=window,
            practice_date="2026-12-21",
            forecast_input=ForecastWindowInput(
                stations=future_target_stations,
                provider="test-forecast-provider",
                issued_at="2026-12-20T03:45:00Z",
                valid_from="2026-12-21T06:00:00+05:30",
                valid_until="2026-12-21T08:00:00+05:30",
            ),
            allow_simulated=False,
            reference_time=REF_TIME,
        )
        self.assertEqual(fresh_forecast.verdict, Verdict.GO)
        # Forecast confidence is capped at MEDIUM — model grid output is
        # not a physical station observation (Phase 2 evidence types).
        self.assertEqual(fresh_forecast.confidence, ConfidenceLevel.MEDIUM)
        self.assertEqual(fresh_forecast.source_timestamp, "2026-12-20T03:45:00Z")
        self.assertEqual(
            fresh_forecast.forecast_valid_from, "2026-12-21T06:00:00+05:30"
        )
        self.assertEqual(
            fresh_forecast.forecast_valid_until, "2026-12-21T08:00:00+05:30"
        )

        # Stale forecast (issued 5 hours ago) must not receive HIGH confidence or GO.
        stale_forecast = score_ground_window(
            ground=self.ground_a,
            session_type=SessionType.HIGH_INTENSITY,
            window=window,
            practice_date="2026-12-21",
            forecast_input=ForecastWindowInput(
                stations=future_target_stations,
                provider="test-forecast-provider",
                issued_at="2026-12-19T23:00:00Z",
                valid_from="2026-12-21T06:00:00+05:30",
                valid_until="2026-12-21T08:00:00+05:30",
            ),
            allow_simulated=False,
            reference_time=REF_TIME,
        )
        self.assertEqual(stale_forecast.confidence, ConfidenceLevel.LOW)
        self.assertEqual(stale_forecast.verdict, Verdict.UNVERIFIED)
        self.assertIn(ScoringFlag.STALE_DATA, stale_forecast.flags)

    def test_no_eligible_recommendation_when_all_hold_or_unverified(self) -> None:
        hold_rec = ScoringResult(
            recommendation_id=build_recommendation_id(
                "g-a", SessionType.FULL_MATCH_SIM, "2026-12-21", "EVENING"
            ),
            ground_id="g-a",
            session_type=SessionType.FULL_MATCH_SIM,
            window_id="EVENING",
            estimated_aqi=160.0,
            confidence_penalty=0.0,
            effective_aqi=160.0,
            confidence=ConfidenceLevel.HIGH,
            confidence_percentage=90.0,
            verdict=Verdict.HOLD,
            flags=(),
            contributing_stations=(),
            generated_at="2026-12-20T04:00:00Z",
        )
        unverified_rec = ScoringResult(
            recommendation_id=build_recommendation_id(
                "g-b", SessionType.FULL_MATCH_SIM, "2026-12-21", "MORNING"
            ),
            ground_id="g-b",
            session_type=SessionType.FULL_MATCH_SIM,
            window_id="MORNING",
            estimated_aqi=None,
            confidence_penalty=None,
            effective_aqi=None,
            confidence=ConfidenceLevel.LOW,
            confidence_percentage=0.0,
            verdict=Verdict.UNVERIFIED,
            flags=(ScoringFlag.NO_VALID_DATA,),
            contributing_stations=(),
            generated_at="2026-12-20T04:00:00Z",
        )

        ranked = rank_grounds([unverified_rec, hold_rec])
        self.assertEqual(ranked[0].result.verdict, Verdict.HOLD)
        summary = summarize_window_rankings(ranked)
        self.assertFalse(summary["has_eligible_recommendation"])
        self.assertIsNone(summary["best_recommendation"])
        self.assertEqual(summary["excluded_count"], 2)


class TestWindowPersistenceAndAPI(unittest.TestCase):
    """Integration tests for DynamoDB multi-window persistence and API filters."""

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
        self.grounds_table = _FakeTable(
            "ground_id",
            [
                {
                    "ground_id": "g-alpha",
                    "name": "Alpha",
                    "city": "Mumbai",
                    "latitude": 18.9389,
                    "longitude": 72.8258,
                }
            ],
        )
        self.snapshots_table = _FakeTable("snapshot_id")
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

    def test_multiple_windows_persist_and_filter_via_api(self) -> None:
        repo = DynamoDBRepository(dynamodb_resource=self.fake_ddb)
        ground = Ground("g-alpha", "Alpha", 18.9389, 72.8258, "Mumbai")
        for item in score_windows(
            [ground],
            SessionType.HIGH_INTENSITY,
            practice_date="2026-12-21",
            reference_time=REF_TIME,
        ):
            repo.save_recommendation(item.result)

        # Also persist a second date to verify historical records remain readable.
        for item in score_windows(
            [ground],
            SessionType.HIGH_INTENSITY,
            practice_date="2026-12-22",
            reference_time=REF_TIME,
        ):
            repo.save_recommendation(item.result)

        self.assertEqual(len(self.recommendations_table.items), 6)

        with patch("boto3.resource", return_value=self.fake_ddb):
            res_filtered = api.lambda_handler(
                {
                    "requestContext": {"http": {"method": "GET"}},
                    "rawPath": "/recommendations",
                    "queryStringParameters": {
                        "session": "HIGH_INTENSITY",
                        "date": "2026-12-21",
                        "window": "EARLY_MORNING",
                        "data_mode": "SIMULATED",
                    },
                },
                None,
            )
            self.assertEqual(res_filtered["statusCode"], 200)
            body = json.loads(res_filtered["body"])
            self.assertEqual(body["count"], 1)
            self.assertEqual(body["recommendations"][0]["window_id"], "EARLY_MORNING")
            self.assertEqual(body["recommendations"][0]["practice_date"], "2026-12-21")
            self.assertEqual(body["recommendations"][0]["data_mode"], "SIMULATED")

            # Invalid date, window, and data_mode must return 400 (never silent default).
            for bad_params in [
                {"session": "HIGH_INTENSITY", "date": "bad-date"},
                {"session": "HIGH_INTENSITY", "window": "NOON"},
                {"session": "HIGH_INTENSITY", "data_mode": "MAGIC"},
            ]:
                bad_res = api.lambda_handler(
                    {
                        "requestContext": {"http": {"method": "GET"}},
                        "rawPath": "/recommendations",
                        "queryStringParameters": bad_params,
                    },
                    None,
                )
                self.assertEqual(bad_res["statusCode"], 400)

    def test_same_ground_date_window_different_sessions_coexist(self) -> None:
        repo = DynamoDBRepository(dynamodb_resource=self.fake_ddb)
        ground = Ground("g-alpha", "Alpha", 18.9389, 72.8258, "Mumbai")
        window = DEFAULT_PRACTICE_WINDOWS["EARLY_MORNING"]

        rec_high = score_ground_window(
            ground=ground,
            session_type=SessionType.HIGH_INTENSITY,
            window=window,
            practice_date="2026-12-21",
            reference_time=REF_TIME,
        )
        rec_light = score_ground_window(
            ground=ground,
            session_type=SessionType.LIGHT_DRILLS,
            window=window,
            practice_date="2026-12-21",
            reference_time=REF_TIME,
        )
        repo.save_recommendation(rec_high)
        repo.save_recommendation(rec_light)

        self.assertEqual(len(self.recommendations_table.items), 2)
        high_results = repo.get_recommendations_by_session(SessionType.HIGH_INTENSITY)
        light_results = repo.get_recommendations_by_session(SessionType.LIGHT_DRILLS)
        self.assertEqual(len(high_results), 1)
        self.assertEqual(len(light_results), 1)
        self.assertEqual(
            high_results[0].recommendation_id,
            "g-alpha#HIGH_INTENSITY#2026-12-21#EARLY_MORNING",
        )
        self.assertEqual(
            light_results[0].recommendation_id,
            "g-alpha#LIGHT_DRILLS#2026-12-21#EARLY_MORNING",
        )


if __name__ == "__main__":
    unittest.main()
