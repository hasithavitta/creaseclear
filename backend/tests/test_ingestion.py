"""Integration tests for provider ingestion, dedupe, and read-time freshness."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.handlers import api, ingest_and_score
from src.models.registry import MonitoringStation
from src.models.scoring import EvidenceType, Ground, SessionType
from src.services.dynamodb_repository import DynamoDBRepository
from src.services.ingestion import ingest_forecasts, ingest_observations, run_provider_ingestion
from src.services.providers.cpcb_ogd import CpcbStationObservation
from src.services.providers.open_meteo import OPEN_METEO_ATTRIBUTION
from src.services.window_config import DEFAULT_PRACTICE_WINDOWS, compute_window_bounds
from src.services.window_scoring import ForecastWindowInput, score_ground_window
from src.utils.geo import parse_utc_timestamp
from tests.test_lambda_integration import _FakeDynamoDBResource, _FakeTable

REF = datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)
PRACTICE_DATE = "2026-12-20"

GROUNDS = [
    Ground("g-wankhede", "Wankhede", 18.9389, 72.8258, "Mumbai", "Asia/Kolkata"),
    Ground("g-chinnaswamy", "Chinnaswamy", 12.9788, 77.5996, "Bengaluru", "Asia/Kolkata"),
]


def _repo() -> tuple[DynamoDBRepository, dict[str, _FakeTable]]:
    tables = {
        "g": _FakeTable("ground_id", []),
        "s": _FakeTable("snapshot_id", []),
        "r": _FakeTable("recommendation_id", []),
        "f": _FakeTable("forecast_id", []),
    }
    repo = DynamoDBRepository(
        dynamodb_resource=_FakeDynamoDBResource(tables),
        grounds_table_name="g",
        snapshots_table_name="s",
        recommendations_table_name="r",
        forecasts_table_name="f",
    )
    return repo, tables


def _om_payload(pm25=50.0, days=3):
    times = []
    values = []
    base = datetime(2026, 12, 20, tzinfo=timezone.utc)
    for d in range(days):
        for h in range(24):
            times.append((base + timedelta(days=d, hours=h)).strftime("%Y-%m-%dT%H:00"))
            values.append(pm25)
    return {
        "hourly": {
            "time": times,
            "pm2_5": values,
            "pm10": [v * 1.5 for v in values],
            "nitrogen_dioxide": [20.0] * len(values),
        }
    }


def _obs(station_id="st-cpcb-mumbai-colaba", lat=18.9100, lon=72.8200,
         aqi=80.0, observed="2026-12-20T09:30:00Z"):
    return CpcbStationObservation(
        station_key="k", station_name="Colaba, Mumbai - MPCB", city="Mumbai",
        state="Maharashtra", station_id=station_id, latitude=lat,
        longitude=lon, aqi=aqi, pollutants={"AQI": aqi}, observed_at=observed,
    )


class TestObservationIngestion(unittest.TestCase):
    def test_distance_matching_and_dedupe(self) -> None:
        repo, tables = _repo()
        obs = [
            _obs(),                                            # ~3km from Wankhede
            _obs(station_id="st-far", lat=28.6, lon=77.2, aqi=200.0),  # Delhi
            _obs(station_id="st-null", aqi=None),              # skipped
        ]
        written, skipped, pairs = ingest_observations(
            repo, GROUNDS, obs, retrieved_at="2026-12-20T10:00:00Z"
        )
        self.assertEqual(written, 1)   # only Wankhede within 25km
        self.assertEqual(skipped, 1)   # aqi=None skipped
        self.assertEqual(pairs, 1)
        snaps = tables["s"].items
        self.assertEqual(len(snaps), 1)
        self.assertEqual(snaps[0]["ground_id"], "g-wankhede")
        self.assertEqual(snaps[0]["evidence_type"], "OBSERVATION")
        self.assertEqual(snaps[0]["provider"], "CPCB (data.gov.in OGD)")

        # Re-ingesting identical observation overwrites, never duplicates.
        written2, _, _ = ingest_observations(
            repo, GROUNDS, obs, retrieved_at="2026-12-20T10:05:00Z"
        )
        self.assertEqual(written2, 1)
        self.assertEqual(len(tables["s"].items), 1)

    def test_registry_station_id_preferred(self) -> None:
        repo, _ = _repo()
        registry = [
            MonitoringStation(
                "st-cpcb-mumbai-colaba", "Colaba, Mumbai", 18.91, 72.82,
                verification_source="t",
            )
        ]
        ingest_observations(repo, GROUNDS, [_obs()], registry_stations=registry)
        # Snapshot uses the verified registry id, not the feed slug.
        self.assertTrue(
            all(i["station_id"] == "st-cpcb-mumbai-colaba" for i in repo._snapshots_table.items)
        )

    def test_observations_feed_scoring_pipeline(self) -> None:
        repo, tables = _repo()
        ingest_observations(repo, GROUNDS, [_obs(aqi=60.0)])
        from src.services.scoring_engine import ScoringEngine
        engine = ScoringEngine()
        ground = GROUNDS[0]
        snapshots = repo.get_snapshots_for_ground(ground.ground_id)
        result = engine.score_ground(
            ground=ground, stations=snapshots,
            session_type=SessionType.FULL_MATCH_SIM, reference_time=REF,
        )
        self.assertEqual(result.evidence_type, EvidenceType.OBSERVATION)
        self.assertIsNotNone(result.estimated_aqi)


class TestForecastIngestion(unittest.TestCase):
    def test_forecasts_persisted_and_deduped(self) -> None:
        repo, tables = _repo()
        fetcher = lambda g: _om_payload(50.0)
        written, inputs_by_date, errors = ingest_forecasts(
            repo, GROUNDS, [PRACTICE_DATE],
            forecast_fetcher=fetcher, reference_time=REF,
        )
        self.assertEqual(errors, [])
        # 2 grounds x 3 windows x 1 date
        self.assertEqual(written, 6)
        self.assertEqual(len(tables["f"].items), 6)
        self.assertEqual(len(inputs_by_date[PRACTICE_DATE]), 6)

        # Second identical run -> same deterministic forecast_ids, no dupes.
        written2, _, _ = ingest_forecasts(
            repo, GROUNDS, [PRACTICE_DATE],
            forecast_fetcher=fetcher, reference_time=REF,
        )
        self.assertEqual(written2, 6)
        self.assertEqual(len(tables["f"].items), 6)

        # Provenance preserved on persisted forecast.
        item = tables["f"].items[0]
        self.assertEqual(item["provider"], "Open-Meteo")
        self.assertEqual(item["model"], "CAMS")
        self.assertIsNone(item["issued_at"])
        self.assertEqual(item["retrieved_at"], "2026-12-20T10:00:00Z")
        self.assertEqual(item["aqi_standard"], "US_EPA_AQI_PM2.5")
        self.assertEqual(item["valid_from"] is not None, True)
        self.assertEqual(item["valid_until"] is not None, True)

    def test_provider_failure_isolated(self) -> None:
        repo, _ = _repo()

        def bad_fetcher(ground):
            if ground.ground_id == "g-wankhede":
                raise RuntimeError("network down")
            return _om_payload(50.0)

        written, inputs_by_date, errors = ingest_forecasts(
            repo, GROUNDS, [PRACTICE_DATE],
            forecast_fetcher=bad_fetcher, reference_time=REF,
        )
        self.assertEqual(written, 3)  # only chinnaswamy windows
        self.assertEqual(len(errors), 1)
        self.assertIn("g-wankhede", errors[0])

    def test_all_sessions_all_windows_scored_from_forecast(self) -> None:
        repo, _ = _repo()
        _, inputs_by_date, _ = ingest_forecasts(
            repo, GROUNDS, [PRACTICE_DATE],
            forecast_fetcher=lambda g: _om_payload(50.0), reference_time=REF,
        )
        forecasts = inputs_by_date[PRACTICE_DATE]
        results = []
        for session in SessionType:
            for window in DEFAULT_PRACTICE_WINDOWS.values():
                for ground in GROUNDS:
                    fc = forecasts[(ground.ground_id, window.window_id)]
                    results.append(
                        score_ground_window(
                            ground=ground, session_type=session, window=window,
                            practice_date=PRACTICE_DATE, forecast_input=fc,
                            allow_simulated=False, reference_time=REF,
                        )
                    )
        self.assertEqual(len(results), 3 * 3 * 2)  # sessions x windows x grounds
        for r in results:
            self.assertEqual(r.evidence_type, EvidenceType.MODEL_FORECAST)
            self.assertEqual(r.data_mode.value, "LIVE")
            self.assertIsNotNone(r.effective_aqi)
            self.assertIsNotNone(r.forecast_valid_from)
            self.assertIsNotNone(r.forecast_valid_until)
            for st in r.contributing_stations:
                self.assertEqual(st.evidence_type, EvidenceType.MODEL_FORECAST)
                # Grid point must never masquerade as a physical station id.
                self.assertTrue(st.station_id.startswith("open-meteo-cams-"))


class TestRunProviderIngestion(unittest.TestCase):
    def test_end_to_end_with_injected_fetchers(self) -> None:
        repo, tables = _repo()
        summary = run_provider_ingestion(
            repo, GROUNDS, reference_time=REF,
            practice_dates=[PRACTICE_DATE],
            observation_fetcher=lambda: [_obs(aqi=75.0)],
            forecast_fetcher=lambda g: _om_payload(50.0),
        )
        self.assertEqual(summary.observations_fetched, 1)
        self.assertEqual(summary.observations_written, 1)
        self.assertEqual(summary.forecasts_written, 6)
        self.assertEqual(summary.errors, [])
        self.assertEqual(len(tables["s"].items), 1)
        self.assertEqual(len(tables["f"].items), 6)

    def test_missing_cpcb_key_reported_not_fabricated(self) -> None:
        repo, tables = _repo()
        env = {k: v for k, v in os.environ.items()
               if k not in ("DATA_GOV_IN_API_KEY", "CPCB_API_KEY_SECRET_NAME")}
        with patch.dict(os.environ, env, clear=True):
            summary = run_provider_ingestion(
                repo, GROUNDS, reference_time=REF,
                practice_dates=[PRACTICE_DATE],
                forecast_fetcher=lambda g: _om_payload(50.0),
            )
        self.assertEqual(summary.observations_written, 0)
        self.assertTrue(
            any("API key" in e for e in summary.errors),
            summary.errors,
        )
        # Forecasts still succeed — providers are independent.
        self.assertEqual(summary.forecasts_written, 6)
        self.assertEqual(len(tables["s"].items), 0)


class TestIngestAndScoreWithProviders(unittest.TestCase):
    def setUp(self) -> None:
        self.env_patch = patch.dict(
            os.environ,
            {
                "GROUNDS_TABLE": "creaseclear-grounds",
                "STATION_SNAPSHOTS_TABLE": "creaseclear-snapshots",
                "GROUND_RECOMMENDATIONS_TABLE": "creaseclear-recommendations",
                "FORECAST_SNAPSHOTS_TABLE": "creaseclear-forecasts",
            },
        )
        self.env_patch.start()
        self.grounds_table = _FakeTable(
            "ground_id",
            [
                {
                    "ground_id": "g-wankhede", "name": "Wankhede",
                    "city": "Mumbai",
                    "latitude": Decimal("18.9389"),
                    "longitude": Decimal("72.8258"),
                }
            ],
        )
        self.tables = {
            "creaseclear-grounds": self.grounds_table,
            "creaseclear-snapshots": _FakeTable("snapshot_id"),
            "creaseclear-recommendations": _FakeTable("recommendation_id"),
            "creaseclear-forecasts": _FakeTable("forecast_id"),
        }
        self.fake_ddb = _FakeDynamoDBResource(self.tables)

    def tearDown(self) -> None:
        self.env_patch.stop()

    def test_use_providers_writes_window_recommendations(self) -> None:
        fake_summary = type("S", (), {})()
        fake_summary.forecast_inputs = {}
        fake_summary.forecast_inputs_by_date = {}
        fake_summary.observations_fetched = 0
        fake_summary.observations_written = 0
        fake_summary.observations_skipped = 0
        fake_summary.forecasts_written = 0
        fake_summary.errors = []

        def fake_ingestion(**kwargs):
            # Build real forecast inputs for the ground so scoring uses them.
            from src.services.providers.open_meteo import (
                build_window_forecast_inputs,
            )
            ground = GROUNDS[0]
            payload = _om_payload(50.0)
            built = build_window_forecast_inputs(
                ground, payload, REF, [PRACTICE_DATE]
            )
            flat = {
                (gid, wid): fc for (gid, wid, _d), fc in built.items()
            }
            fake_summary.forecast_inputs = flat
            fake_summary.forecast_inputs_by_date = {PRACTICE_DATE: flat}
            return fake_summary

        with patch("boto3.resource", return_value=self.fake_ddb), patch(
            "src.services.ingestion.run_provider_ingestion", side_effect=fake_ingestion
        ):
            res = ingest_and_score.ingest_and_score(
                reference_time=REF,
                include_windows=True,
                practice_date=PRACTICE_DATE,
                use_providers=True,
                allow_simulated_windows=False,
            )
        self.assertEqual(res["recommendations_written"], 12)  # 3 sessions x (1 + 3 windows)
        window_recs = [
            i for i in self.tables["creaseclear-recommendations"].items
            if i.get("window_id")
        ]
        self.assertEqual(len(window_recs), 9)
        for rec in window_recs:
            self.assertEqual(rec["evidence_type"], "MODEL_FORECAST")
            self.assertEqual(rec["data_mode"], "LIVE")


class TestReadTimeFreshness(unittest.TestCase):
    def _result(self, **overrides):
        from src.models.scoring import (
            ConfidenceLevel, ScoringFlag, ScoringResult, SessionType, Verdict,
        )
        base = dict(
            ground_id="g1", session_type=SessionType.LIGHT_DRILLS,
            estimated_aqi=80.0, effective_aqi=85.0, confidence=ConfidenceLevel.MEDIUM,
            confidence_percentage=60.0, verdict=Verdict.GO,
            flags=(), contributing_stations=(),
            generated_at="2026-12-20T10:00:00Z",
        )
        base.update(overrides)
        return ScoringResult(**base)

    def test_fresh_record_untouched(self) -> None:
        now = datetime(2026, 12, 20, 11, 0, tzinfo=timezone.utc)
        with patch.object(api, "RECOMMENDATION_MAX_AGE_HOURS", 6.0):
            out = api._apply_read_time_freshness(self._result(), now)
        self.assertEqual(out.verdict.value, "GO")
        self.assertEqual(out.effective_aqi, 85.0)

    def test_old_record_invalidated(self) -> None:
        now = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)  # +24h
        with patch.object(api, "RECOMMENDATION_MAX_AGE_HOURS", 6.0):
            out = api._apply_read_time_freshness(self._result(), now)
        self.assertEqual(out.verdict.value, "UNVERIFIED")
        self.assertIsNone(out.effective_aqi)
        self.assertIsNone(out.estimated_aqi)
        self.assertIn("STALE_DATA", [f.value for f in out.flags])

    def test_expired_forecast_invalidated(self) -> None:
        now = datetime(2026, 12, 20, 13, 0, tzinfo=timezone.utc)
        result = self._result(
            forecast_valid_until="2026-12-20T12:30:00+00:00",
            generated_at="2026-12-20T10:00:00Z",
        )
        with patch.object(api, "RECOMMENDATION_MAX_AGE_HOURS", 100.0):
            out = api._apply_read_time_freshness(result, now)
        self.assertEqual(out.verdict.value, "UNVERIFIED")
        self.assertIn("STALE_DATA", [f.value for f in out.flags])

    def test_unexpired_forecast_untouched(self) -> None:
        now = datetime(2026, 12, 20, 10, 30, tzinfo=timezone.utc)
        result = self._result(
            forecast_valid_until="2026-12-20T12:30:00+00:00",
            generated_at="2026-12-20T10:00:00Z",
        )
        with patch.object(api, "RECOMMENDATION_MAX_AGE_HOURS", 100.0):
            out = api._apply_read_time_freshness(result, now)
        self.assertEqual(out.verdict.value, "GO")


if __name__ == "__main__":
    unittest.main()
