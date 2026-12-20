"""Tests for Open-Meteo/CAMS and CPCB OGD provider adapters (mocked HTTP)."""

from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.models.scoring import EvidenceType, Ground
from src.services.aqi import pm25_to_us_epa_aqi
from src.services.providers import cpcb_ogd, open_meteo
from src.services.providers.cpcb_ogd import CpcbStationObservation

REF = datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)
GROUND = Ground("g-wankhede", "Wankhede", 18.9389, 72.8258, "Mumbai")


def _om_payload(pm25_values, start_hour=0):
    times = [
        f"2026-12-20T{h:02d}:00" for h in range(start_hour, start_hour + len(pm25_values))
    ]
    return {
        "latitude": 18.9389,
        "longitude": 72.8258,
        "generationtime_ms": 0.3,
        "hourly": {
            "time": times,
            "pm2_5": pm25_values,
            "pm10": [None if v is None else v * 1.5 for v in pm25_values],
            "nitrogen_dioxide": [20.0] * len(pm25_values),
        },
        "hourly_units": {"pm2_5": "μg/m³"},
    }


class TestUsEpaAqi(unittest.TestCase):
    def test_breakpoints(self) -> None:
        self.assertEqual(pm25_to_us_epa_aqi(0.0), 0.0)
        self.assertAlmostEqual(pm25_to_us_epa_aqi(12.0), 50.0)
        self.assertAlmostEqual(pm25_to_us_epa_aqi(12.1), 51.0, places=1)
        self.assertAlmostEqual(pm25_to_us_epa_aqi(35.5), 101.0, places=1)
        self.assertTrue(400.0 < pm25_to_us_epa_aqi(600.0) < 430.0)
        self.assertEqual(pm25_to_us_epa_aqi(1000.5), 500.0)

    def test_rejects_invalid(self) -> None:
        with self.assertRaises(ValueError):
            pm25_to_us_epa_aqi(-1.0)


class TestOpenMeteoAdapter(unittest.TestCase):
    def test_fetch_builds_url_and_validates(self) -> None:
        seen = {}

        def fake_get(url, timeout):
            seen["url"] = url
            return _om_payload([50.0] * 48)

        payload = open_meteo.fetch_air_quality_forecast(
            18.9389, 72.8258, http_get=fake_get
        )
        self.assertIn("air-quality-api.open-meteo.com", seen["url"])
        self.assertIn("latitude=18.938900", seen["url"])
        self.assertIn("pm2_5", seen["url"])
        self.assertIn("timezone=UTC", seen["url"])
        self.assertEqual(len(payload["hourly"]["time"]), 48)

    def test_fetch_rejects_malformed(self) -> None:
        with self.assertRaises(ValueError):
            open_meteo.fetch_air_quality_forecast(
                18.9, 72.8, http_get=lambda u, t: {"foo": "bar"}
            )
        with self.assertRaises(ValueError):
            open_meteo.fetch_air_quality_forecast(
                18.9,
                72.8,
                http_get=lambda u, t: {"hourly": {"time": [], "pm2_5": []}},
            )

    def test_parse_skips_invalid_and_missing(self) -> None:
        payload = _om_payload([50.0, None, -5.0, 60.0])
        payload["hourly"]["time"].insert(1, "not-a-time")
        readings = open_meteo.parse_hourly_series(payload)
        # 'not-a-time' row dropped; remaining rows keep index alignment.
        self.assertEqual(len(readings), 4)
        by_hour = {r.valid_at.hour: r for r in readings}
        self.assertEqual(by_hour[0].pm25_ugm3, 50.0)
        self.assertIsNone(by_hour[1].pm25_ugm3)  # -5.0 rejected
        self.assertEqual(by_hour[2].pm25_ugm3, 60.0)

    def test_window_forecast_inputs_are_model_forecast(self) -> None:
        payload = _om_payload([50.0] * 72)  # 3 days of constant PM2.5
        inputs = open_meteo.build_window_forecast_inputs(
            GROUND, payload, REF, ["2026-12-20"]
        )
        self.assertEqual(len(inputs), 3)  # 3 windows
        for (gid, wid, _date), forecast in inputs.items():
            self.assertEqual(gid, "g-wankhede")
            self.assertEqual(forecast.provider, "Open-Meteo")
            self.assertEqual(forecast.model, "CAMS")
            # Open-Meteo exposes no CAMS issue time: issued_at stays None,
            # retrieval time is preserved separately.
            self.assertIsNone(forecast.issued_at)
            self.assertIsNone(forecast.forecast_generated_at)
            self.assertEqual(
                forecast.retrieved_at, "2026-12-20T10:00:00Z"
            )
            self.assertEqual(forecast.aqi_standard, "US_EPA_AQI_PM2.5")
            self.assertIsNotNone(forecast.valid_from)
            self.assertIsNotNone(forecast.valid_until)
            self.assertEqual(len(forecast.stations), 1)
            st = forecast.stations[0]
            self.assertEqual(st.evidence_type, EvidenceType.MODEL_FORECAST)
            self.assertNotIn("station", st.station_id.split("-")[0])
            # PM2.5=50 -> US EPA AQI ~136-137, constant across windows.
            self.assertIsNotNone(st.aqi)
            self.assertTrue(130.0 < st.aqi < 140.0)
            self.assertEqual(
                forecast.max_issue_age_hours,
                open_meteo.OPEN_METEO_MAX_ISSUE_AGE_HOURS,
            )

    def test_window_without_coverage_yields_null_aqi(self) -> None:
        # Payload covers only Dec 20; Dec 25 windows get no readings.
        payload = _om_payload([50.0] * 72)
        inputs = open_meteo.build_window_forecast_inputs(
            GROUND, payload, REF, ["2026-12-25"]
        )
        for forecast in inputs.values():
            self.assertIsNone(forecast.stations[0].aqi)


class TestCpcbOgdAdapter(unittest.TestCase):
    RECORDS = [
        {
            "country": "India",
            "state": "Maharashtra",
            "city": "Mumbai",
            "station": "Colaba, Mumbai - MPCB",
            "last_update": "20-12-2026 15:30:00",
            "latitude": "18.9100",
            "longitude": "72.8200",
            "pollutant_id": "PM2.5",
            "avg_value": "55",
        },
        {
            "country": "India",
            "state": "Maharashtra",
            "city": "Mumbai",
            "station": "Colaba, Mumbai - MPCB",
            "last_update": "20-12-2026 15:30:00",
            "latitude": "18.9100",
            "longitude": "72.8200",
            "pollutant_id": "NO2",
            "avg_value": "22",
        },
        {
            "country": "India",
            "state": "Maharashtra",
            "city": "Mumbai",
            "station": "Worli, Mumbai - MPCB",
            "last_update": "20-12-2026 15:30:00",
            "latitude": "18.9936",
            "longitude": "72.8128",
            "pollutant_id": "PM10",
            "avg_value": "120",
        },
        {
            # Future-dated -> rejected.
            "country": "India",
            "state": "Maharashtra",
            "city": "Mumbai",
            "station": "Future, Mumbai - MPCB",
            "last_update": "21-12-2026 10:00:00",
            "latitude": "19.0",
            "longitude": "72.9",
            "pollutant_id": "PM2.5",
            "avg_value": "10",
        },
        {
            # Invalid coordinates -> rejected.
            "country": "India",
            "state": "Maharashtra",
            "city": "Mumbai",
            "station": "Bad, Mumbai - MPCB",
            "last_update": "20-12-2026 15:30:00",
            "latitude": "999",
            "longitude": "72.0",
            "pollutant_id": "PM2.5",
            "avg_value": "10",
        },
    ]

    def _fetch(self, records=None, key="test-key"):
        payload = {"records": self.RECORDS if records is None else records}
        return cpcb_ogd.fetch_station_observations(
            api_key=key,
            http_get=lambda u, t: payload,
            reference_time=REF,
        )

    def test_api_key_resolution_order(self) -> None:
        self.assertEqual(
            cpcb_ogd.resolve_api_key(env={"DATA_GOV_IN_API_KEY": "env-key"}),
            "env-key",
        )
        self.assertEqual(
            cpcb_ogd.resolve_api_key(
                env={"CPCB_API_KEY_SECRET_NAME": "sec"},
                secret_loader=lambda name: "secret-key",
            ),
            "secret-key",
        )
        self.assertIsNone(cpcb_ogd.resolve_api_key(env={}))

    def test_missing_key_raises(self) -> None:
        import os

        old = os.environ.pop("DATA_GOV_IN_API_KEY", None)
        old2 = os.environ.pop("CPCB_API_KEY_SECRET_NAME", None)
        try:
            with self.assertRaises(RuntimeError):
                cpcb_ogd.fetch_station_observations(http_get=lambda u, t: {})
        finally:
            if old is not None:
                os.environ["DATA_GOV_IN_API_KEY"] = old
            if old2 is not None:
                os.environ["CPCB_API_KEY_SECRET_NAME"] = old2

    def test_grouping_pollutants_and_rejections(self) -> None:
        obs = self._fetch()
        # Future + invalid-coordinate stations rejected -> 2 stations remain.
        self.assertEqual(len(obs), 2)
        by_name = {o.station_name: o for o in obs}
        colaba = by_name["Colaba, Mumbai - MPCB"]
        self.assertEqual(colaba.pollutants, {"PM2.5": 55.0, "NO2": 22.0})
        # No AQI row in feed -> aqi stays None (never fabricated).
        self.assertIsNone(colaba.aqi)
        self.assertEqual(colaba.evidence_type, EvidenceType.OBSERVATION)
        # IST 15:30 -> 10:00 UTC.
        self.assertEqual(colaba.observed_at, "2026-12-20T10:00:00Z")
        self.assertTrue(colaba.station_id.startswith("st-cpcb-"))

    def test_aqi_row_populates_aqi(self) -> None:
        records = [
            {
                "station": "Colaba, Mumbai - MPCB",
                "city": "Mumbai",
                "state": "Maharashtra",
                "last_update": "20-12-2026 15:30:00",
                "latitude": "18.91",
                "longitude": "72.82",
                "pollutant_id": "AQI",
                "avg_value": "183",
            }
        ]
        obs = self._fetch(records=records)
        self.assertEqual(len(obs), 1)
        self.assertEqual(obs[0].aqi, 183.0)

    def test_malformed_response_rejected(self) -> None:
        with self.assertRaises(ValueError):
            cpcb_ogd.fetch_station_observations(
                api_key="k", http_get=lambda u, t: {"no_records": []}
            )


if __name__ == "__main__":
    unittest.main()
