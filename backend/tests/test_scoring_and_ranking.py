"""Unit tests for session types, configurable thresholds, output, and ranking."""

from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.models.scoring import (
    ConfidenceLevel,
    Ground,
    ScoringFlag,
    ScoringResult,
    SessionThresholds,
    SessionType,
    StationReading,
    Verdict,
)
from src.services.scoring_engine import ScoringEngine
from src.services.session_ranking import rank_grounds

REF_TIME = datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)


class TestSessionTypesAndRanking(unittest.TestCase):
    """Tests for session-specific verdicts, output structure, and ground ranking."""

    def setUp(self) -> None:
        self.engine = ScoringEngine()
        self.ground_a = Ground("g-alpha", "Alpha Ground", 19.0760, 72.8777, "Mumbai")
        self.ground_b = Ground("g-beta", "Beta Ground", 12.9716, 77.5946, "Bengaluru")
        self.ground_c = Ground("g-gamma", "Gamma Ground", 13.0827, 80.2707, "Chennai")

    def test_all_three_session_types_with_same_aqi(self) -> None:
        # AQI = 115.0:
        # FULL_MATCH_SIM (caution=100, hold=150) -> CAUTION
        # HIGH_INTENSITY (caution=125, hold=175) -> GO
        # LIGHT_DRILLS   (caution=150, hold=200) -> GO
        stations = [
            StationReading("st-1", 19.0760, 72.8777, 115.0, "2026-12-20T09:45:00Z"),
            StationReading("st-2", 19.0800, 72.8800, 115.0, "2026-12-20T09:45:00Z"),
        ]

        res_full = self.engine.score_ground(
            self.ground_a, stations, SessionType.FULL_MATCH_SIM, REF_TIME
        )
        res_high = self.engine.score_ground(
            self.ground_a, stations, SessionType.HIGH_INTENSITY, REF_TIME
        )
        res_light = self.engine.score_ground(
            self.ground_a, stations, SessionType.LIGHT_DRILLS, REF_TIME
        )

        self.assertEqual(res_full.verdict, Verdict.CAUTION)
        self.assertEqual(res_high.verdict, Verdict.GO)
        self.assertEqual(res_light.verdict, Verdict.GO)

    def test_custom_configurable_thresholds(self) -> None:
        custom_engine = ScoringEngine(
            session_thresholds={
                SessionType.FULL_MATCH_SIM: SessionThresholds(50.0, 80.0),
                SessionType.HIGH_INTENSITY: SessionThresholds(75.0, 100.0),
                SessionType.LIGHT_DRILLS: SessionThresholds(100.0, 125.0),
            }
        )
        stations = [
            StationReading("st-1", 19.0760, 72.8777, 85.0, "2026-12-20T09:45:00Z"),
            StationReading("st-2", 19.0800, 72.8800, 85.0, "2026-12-20T09:45:00Z"),
        ]
        res = custom_engine.score_ground(
            self.ground_a, stations, SessionType.FULL_MATCH_SIM, REF_TIME
        )
        self.assertEqual(res.verdict, Verdict.HOLD)

    def test_ground_ranking_order(self) -> None:
        # g-alpha: AQI 90, fresh (0.25h) -> GO, HIGH confidence -> Rank 1
        # g-beta:  AQI 115, fresh (0.25h) -> CAUTION (FULL_MATCH_SIM) -> Rank 2
        # g-gamma: AQI 40, stale (5.0h) -> UNVERIFIED, LOW confidence -> Rank 3
        stations_by_ground = {
            "g-alpha": [
                StationReading("a1", 19.0760, 72.8777, 90.0, "2026-12-20T09:45:00Z"),
                StationReading("a2", 19.0800, 72.8800, 90.0, "2026-12-20T09:45:00Z"),
            ],
            "g-beta": [
                StationReading("b1", 12.9716, 77.5946, 115.0, "2026-12-20T09:45:00Z"),
                StationReading("b2", 12.9750, 77.5980, 115.0, "2026-12-20T09:45:00Z"),
            ],
            "g-gamma": [
                StationReading("c1", 13.0827, 80.2707, 40.0, "2026-12-20T05:00:00Z"),
                StationReading("c2", 13.0850, 80.2730, 40.0, "2026-12-20T05:00:00Z"),
            ],
        }

        ranked = self.engine.score_and_rank_grounds(
            grounds=[self.ground_c, self.ground_b, self.ground_a],
            stations_by_ground=stations_by_ground,
            session_type=SessionType.FULL_MATCH_SIM,
            reference_time=REF_TIME,
        )

        self.assertEqual(
            [item.result.ground_id for item in ranked],
            ["g-alpha", "g-beta", "g-gamma"],
        )
        self.assertEqual([item.rank for item in ranked], [1, 2, 3])

    def test_output_structure_serialization(self) -> None:
        stations = [
            StationReading("st-1", 19.0760, 72.8777, 70.0, "2026-12-20T09:30:00Z"),
        ]
        result = self.engine.score_ground(
            self.ground_a, stations, SessionType.HIGH_INTENSITY, REF_TIME
        )
        payload = result.to_dict()

        expected_keys = {
            "ground_id",
            "session_type",
            "estimated_aqi",
            "confidence_penalty",
            "effective_aqi",
            "confidence",
            "confidence_percentage",
            "verdict",
            "flags",
            "contributing_stations",
            "generated_at",
            "explanation",
        }
        self.assertTrue(expected_keys.issubset(payload.keys()))

        station_entry = payload["contributing_stations"][0]  # type: ignore[index]
        self.assertEqual(
            set(station_entry.keys()),
            {
                "station_id",
                "distance_km",
                "age_hours",
                "aqi",
                "raw_weight",
                "normalized_weight",
                "evidence_type",
            },
        )

    def test_confidence_penalties_and_missing_aqi(self) -> None:
        # HIGH confidence -> +0 penalty
        high_stations = [
            StationReading("s1", 19.0760, 72.8777, 100.0, "2026-12-20T09:45:00Z"),
            StationReading("s2", 19.0800, 72.8800, 100.0, "2026-12-20T09:45:00Z"),
        ]
        res_high = self.engine.score_ground(
            self.ground_a, high_stations, SessionType.FULL_MATCH_SIM, REF_TIME
        )
        self.assertEqual(res_high.confidence, ConfidenceLevel.HIGH)
        self.assertEqual(res_high.confidence_penalty, 0.0)
        self.assertAlmostEqual(res_high.effective_aqi, 100.0, places=6)

        # MEDIUM confidence (2.0h old, 2 stations -> 70%) -> +15 penalty
        med_stations = [
            StationReading("s1", 19.0760, 72.8777, 100.0, "2026-12-20T08:00:00Z"),
            StationReading("s2", 19.0800, 72.8800, 100.0, "2026-12-20T08:00:00Z"),
        ]
        res_med = self.engine.score_ground(
            self.ground_a, med_stations, SessionType.FULL_MATCH_SIM, REF_TIME
        )
        self.assertEqual(res_med.confidence, ConfidenceLevel.MEDIUM)
        self.assertEqual(res_med.confidence_penalty, 15.0)
        self.assertAlmostEqual(res_med.effective_aqi, 115.0, places=6)

        # LOW confidence (1 station, 2.5h old, HIGH_VARIANCE -> <40%) -> +30 penalty
        low_stations = [
            StationReading("s1", 19.0760, 72.8777, 50.0, "2026-12-20T07:30:00Z"),
            StationReading("s2", 19.0800, 72.8800, 120.0, "2026-12-20T07:30:00Z"),
        ]
        res_low = self.engine.score_ground(
            self.ground_a, low_stations, SessionType.FULL_MATCH_SIM, REF_TIME
        )
        self.assertEqual(res_low.confidence, ConfidenceLevel.LOW)
        self.assertEqual(res_low.confidence_penalty, 30.0)
        assert res_low.estimated_aqi is not None and res_low.effective_aqi is not None
        self.assertAlmostEqual(
            res_low.effective_aqi, res_low.estimated_aqi + 30.0, places=6
        )

        # Missing AQI -> None penalty and None effective_aqi
        res_missing = self.engine.score_ground(
            self.ground_a, [], SessionType.FULL_MATCH_SIM, REF_TIME
        )
        self.assertIsNone(res_missing.estimated_aqi)
        self.assertIsNone(res_missing.confidence_penalty)
        self.assertIsNone(res_missing.effective_aqi)

    def test_low_confidence_cannot_receive_go_and_becomes_caution(self) -> None:
        # 2.9h old + HIGH_VARIANCE -> LOW confidence, but estimated_aqi ~ 50 -> effective ~ 80 (< 100).
        # Safeguard must downgrade otherwise-GO to CAUTION.
        stations = [
            StationReading("s-near", 19.0760, 72.8777, 50.0, "2026-12-20T07:06:00Z"),
            StationReading("s-far", 19.1500, 72.9200, 130.0, "2026-12-20T07:06:00Z"),
        ]
        res = self.engine.score_ground(
            self.ground_a, stations, SessionType.FULL_MATCH_SIM, REF_TIME
        )
        self.assertEqual(res.confidence, ConfidenceLevel.LOW)
        self.assertIn(ScoringFlag.HIGH_VARIANCE, res.flags)
        assert res.effective_aqi is not None
        self.assertLess(res.effective_aqi, 100.0)
        self.assertEqual(res.verdict, Verdict.CAUTION)

    def test_effective_aqi_primary_ranking_and_tie_breaking(self) -> None:
        # Ground A: est=110, HIGH (+0) -> eff=110
        # Ground B: est=95, LOW (+30) -> eff=125
        # Ground C: est=95, MEDIUM (+15) -> eff=110 (tie with A on eff=110, A wins by confidence HIGH < MEDIUM)
        # Ground D: stale UNVERIFIED with est=40, LOW (+30) -> eff=70 (must rank AFTER eligible)
        # Ground E: missing AQI -> eff=None (must rank last, never treated as 0)
        rec_a = ScoringResult(
            "g-a", SessionType.FULL_MATCH_SIM, 110.0, 110.0,
            ConfidenceLevel.HIGH, 90.0, Verdict.CAUTION, (), (), "2026-12-20T10:00:00Z",
            freshest_age_hours=0.5, confidence_penalty=0.0,
        )
        rec_b = ScoringResult(
            "g-b", SessionType.FULL_MATCH_SIM, 95.0, 125.0,
            ConfidenceLevel.LOW, 30.0, Verdict.CAUTION, (), (), "2026-12-20T10:00:00Z",
            freshest_age_hours=0.5, confidence_penalty=30.0,
        )
        rec_c = ScoringResult(
            "g-c", SessionType.FULL_MATCH_SIM, 95.0, 110.0,
            ConfidenceLevel.MEDIUM, 65.0, Verdict.CAUTION, (), (), "2026-12-20T10:00:00Z",
            freshest_age_hours=0.5, confidence_penalty=15.0,
        )
        rec_d = ScoringResult(
            "g-d", SessionType.FULL_MATCH_SIM, 40.0, 70.0,
            ConfidenceLevel.LOW, 25.0, Verdict.UNVERIFIED, (ScoringFlag.STALE_DATA,), (),
            "2026-12-20T10:00:00Z", freshest_age_hours=4.0, confidence_penalty=30.0,
        )
        rec_e = ScoringResult(
            "g-e", SessionType.FULL_MATCH_SIM, None, None,
            ConfidenceLevel.LOW, 0.0, Verdict.UNVERIFIED, (ScoringFlag.NO_VALID_DATA,), (),
            "2026-12-20T10:00:00Z", freshest_age_hours=None, confidence_penalty=None,
        )

        ranked = rank_grounds([rec_e, rec_d, rec_b, rec_c, rec_a])
        self.assertEqual(
            [item.result.ground_id for item in ranked],
            ["g-a", "g-c", "g-b", "g-d", "g-e"],
        )

    def test_hold_ranks_after_go_and_caution_even_with_lower_effective_aqi(self) -> None:
        # Even if a HOLD record had a lower effective_aqi (e.g. mixed thresholds),
        # HOLD (tier 1) must rank after GO/CAUTION (tier 0) and before UNVERIFIED (tier 2).
        rec_caution = ScoringResult(
            "g-caution", SessionType.FULL_MATCH_SIM, 120.0, 120.0,
            ConfidenceLevel.HIGH, 90.0, Verdict.CAUTION, (), (), "2026-12-20T10:00:00Z",
            freshest_age_hours=0.5, confidence_penalty=0.0,
        )
        rec_hold = ScoringResult(
            "g-hold", SessionType.FULL_MATCH_SIM, 90.0, 90.0,
            ConfidenceLevel.HIGH, 90.0, Verdict.HOLD, (), (), "2026-12-20T10:00:00Z",
            freshest_age_hours=0.5, confidence_penalty=0.0,
        )
        rec_unverified = ScoringResult(
            "g-unverified", SessionType.FULL_MATCH_SIM, 40.0, 70.0,
            ConfidenceLevel.LOW, 25.0, Verdict.UNVERIFIED, (ScoringFlag.STALE_DATA,), (),
            "2026-12-20T10:00:00Z", freshest_age_hours=4.0, confidence_penalty=30.0,
        )

        ranked = rank_grounds([rec_unverified, rec_hold, rec_caution])
        self.assertEqual(
            [item.result.ground_id for item in ranked],
            ["g-caution", "g-hold", "g-unverified"],
        )


if __name__ == "__main__":
    unittest.main()
