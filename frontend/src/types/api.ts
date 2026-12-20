/**
 * TypeScript contracts mirroring the CreaseClear backend response schemas.
 * Source of truth: backend/src/models/scoring.py `ScoringResult.to_dict()`,
 * backend/src/handlers/api.py, and backend/src/services/window_scoring.py
 * `summarize_window_rankings()`.
 */

export type SessionType = "FULL_MATCH_SIM" | "HIGH_INTENSITY" | "LIGHT_DRILLS";
export type ConfidenceLevel = "HIGH" | "MEDIUM" | "LOW";
export type Verdict = "GO" | "CAUTION" | "HOLD" | "UNVERIFIED";
export type ScoringFlag =
  | "STALE_DATA"
  | "HIGH_VARIANCE"
  | "NO_VALID_DATA"
  | "SINGLE_STATION";
export type DataMode = "LIVE" | "CACHED" | "SIMULATED";
export type WindowId = "EARLY_MORNING" | "MORNING" | "EVENING";

/** Public session aliases accepted by GET /recommendations `session` param. */
export type ApiSessionAlias =
  | "match"
  | "full_match_sim"
  | "bowling"
  | "high_intensity"
  | "conditioning"
  | "fielding"
  | "light_drills"
  | "light"
  | "recovery";

export interface WeightedStation {
  station_id: string;
  distance_km: number;
  age_hours: number;
  aqi: number;
  raw_weight: number;
  normalized_weight: number;
}

/** Shape returned by ScoringResult.to_dict() plus the ranking `rank` field. */
export interface Recommendation {
  rank: number;
  recommendation_id: string | null;
  ground_id: string;
  session_type: SessionType;
  window_id: WindowId | null;
  window_start: string | null;
  window_end: string | null;
  practice_date: string | null;
  timezone: string | null;
  estimated_aqi: number | null;
  confidence_penalty: number | null;
  effective_aqi: number | null;
  confidence: ConfidenceLevel;
  confidence_percentage: number;
  verdict: Verdict;
  flags: ScoringFlag[];
  contributing_stations: WeightedStation[];
  data_mode: DataMode | null;
  source_provider: string | null;
  source_timestamp: string | null;
  forecast_valid_from: string | null;
  forecast_valid_until: string | null;
  generated_at: string;
  explanation: string | null;
}

export interface ExcludedRecommendation {
  recommendation_id: string | null;
  ground_id: string;
  window_id: WindowId | null;
  verdict: Verdict;
  reason: string | null;
}

/** GET /recommendations 200 response. */
export interface RecommendationsResponse {
  session: string;
  session_type: SessionType;
  filters: {
    date: string | null;
    window: string | null;
    data_mode: DataMode | null;
  };
  count: number;
  has_eligible_recommendation: boolean;
  best_recommendation: Recommendation | null;
  selection_reason: string;
  excluded_count: number;
  excluded_recommendations: ExcludedRecommendation[];
  recommendations: Recommendation[];
}

export interface GetRecommendationsParams {
  session?: ApiSessionAlias;
  date?: string;
  window?: WindowId;
  data_mode?: DataMode;
}

/** Ranking summary row used by the stale-station demo endpoint. */
export interface RankingSummaryRow {
  rank: number;
  ground_id: string;
  verdict: Verdict;
  confidence: ConfidenceLevel;
  confidence_percentage: number;
  estimated_aqi: number | null;
  confidence_penalty: number | null;
  effective_aqi: number | null;
}

export interface GroundSnapshot {
  rank: number;
  confidence: ConfidenceLevel;
  confidence_percentage: number;
  verdict: Verdict;
  estimated_aqi: number | null;
  confidence_penalty: number | null;
  effective_aqi: number | null;
  flags: ScoringFlag[];
  previous_estimated_aqi?: number | null;
  stale_data_label?: string;
}

export interface AffectedStation {
  station_id: string;
  distance_km: number;
  original_observed_at: string | null;
  simulated_observed_at: string;
  simulated_age_hours: number;
}

/** POST /demo/stale-station 200 response. */
export interface StaleStationResponse {
  simulated: boolean;
  simulation_notice: string;
  ground_id: string;
  session: string;
  session_type: SessionType;
  affected_station: AffectedStation;
  before: GroundSnapshot;
  after: GroundSnapshot;
  ranking_before: RankingSummaryRow[];
  ranking_after: RankingSummaryRow[];
}

export interface StaleStationRequest {
  ground_id?: string;
  session?: ApiSessionAlias;
  reference_time?: string;
}

export interface ApiErrorPayload {
  error: string;
}
