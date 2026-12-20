/**
 * Deterministic bundled fixtures for local demo mode.
 *
 * These values are SYNTHETIC demonstration data. They mimic the shape and
 * semantics of backend responses but are NOT live measurements and are NOT
 * produced by the scoring engine. Every fixture is labeled data_mode
 * "SIMULATED" so the UI can badge it honestly.
 *
 * Ground coverage uses only metadata verified in the repository
 * (g-wankhede, g-chinnaswamy — see src/lib/groundMeta.ts).
 */

import type {
  ApiSessionAlias,
  DataMode,
  GetRecommendationsParams,
  Recommendation,
  RecommendationsResponse,
  SessionType,
  StaleStationResponse,
  WindowId,
} from "../types/api";
import { getGroundMeta } from "./groundMeta";

const SIMULATED_PROVIDER = "creaseclear-demo-scenario";

const SESSION_ALIAS_MAP: Record<ApiSessionAlias, SessionType> = {
  match: "FULL_MATCH_SIM",
  full_match_sim: "FULL_MATCH_SIM",
  bowling: "HIGH_INTENSITY",
  high_intensity: "HIGH_INTENSITY",
  conditioning: "HIGH_INTENSITY",
  fielding: "LIGHT_DRILLS",
  light_drills: "LIGHT_DRILLS",
  light: "LIGHT_DRILLS",
  recovery: "LIGHT_DRILLS",
};

export function resolveSessionAlias(alias?: ApiSessionAlias): SessionType {
  return SESSION_ALIAS_MAP[alias ?? "bowling"];
}

const WINDOW_ORDER: WindowId[] = ["EARLY_MORNING", "MORNING", "EVENING"];

const WINDOW_LABELS: Record<WindowId, string> = {
  EARLY_MORNING: "Early Morning",
  MORNING: "Morning",
  EVENING: "Evening",
};

const WINDOW_TIMES: Record<WindowId, [string, string]> = {
  EARLY_MORNING: ["06:00", "08:00"],
  MORNING: ["08:00", "10:00"],
  EVENING: ["16:00", "18:00"],
};

const TIMEZONE = "Asia/Kolkata";

/** Today's practice date in the ground timezone (YYYY-MM-DD). */
function todayLocal(): string {
  return new Date().toLocaleDateString("en-CA", { timeZone: TIMEZONE });
}

function windowBoundsISO(date: string, windowId: WindowId): [string, string] {
  const [sh, sm] = WINDOW_TIMES[windowId][0].split(":").map(Number);
  const [eh, em] = WINDOW_TIMES[windowId][1].split(":").map(Number);
  const pad = (n: number) => String(n).padStart(2, "0");
  return [
    `${date}T${pad(sh)}:${pad(sm)}:00+05:30`,
    `${date}T${pad(eh)}:${pad(em)}:00+05:30`,
  ];
}

interface WindowSpec {
  groundId: string;
  windowId: WindowId;
  estimatedAqi: number;
  confidence: "HIGH" | "MEDIUM" | "LOW";
  confidencePct: number;
  verdict: Recommendation["verdict"];
  flags: Recommendation["flags"];
  stations: Recommendation["contributing_stations"];
}

/** Deterministic per-window/per-ground scenario matrix (synthetic). */
const SCENARIOS: Record<WindowId, WindowSpec[]> = {
  EARLY_MORNING: [
    {
      groundId: "g-wankhede",
      windowId: "EARLY_MORNING",
      estimatedAqi: 71.4,
      confidence: "HIGH",
      confidencePct: 88,
      verdict: "GO",
      flags: [],
      stations: [
        { station_id: "sim-g-wankhede-1", distance_km: 0.42, age_hours: 0.25, aqi: 70.1, raw_weight: 0.81, normalized_weight: 0.55 },
        { station_id: "sim-g-wankhede-2", distance_km: 1.85, age_hours: 0.42, aqi: 74.8, raw_weight: 0.44, normalized_weight: 0.45 },
      ],
    },
    {
      groundId: "g-chinnaswamy",
      windowId: "EARLY_MORNING",
      estimatedAqi: 89.6,
      confidence: "MEDIUM",
      confidencePct: 62,
      verdict: "GO",
      flags: ["SINGLE_STATION"],
      stations: [
        { station_id: "sim-g-chinnaswamy-1", distance_km: 0.55, age_hours: 0.5, aqi: 89.6, raw_weight: 0.72, normalized_weight: 1.0 },
      ],
    },
  ],
  MORNING: [
    {
      groundId: "g-wankhede",
      windowId: "MORNING",
      estimatedAqi: 117.8,
      confidence: "HIGH",
      confidencePct: 84,
      verdict: "GO",
      flags: [],
      stations: [
        { station_id: "sim-g-wankhede-1", distance_km: 0.42, age_hours: 0.25, aqi: 115.2, raw_weight: 0.8, normalized_weight: 0.52 },
        { station_id: "sim-g-wankhede-2", distance_km: 1.85, age_hours: 0.42, aqi: 122.4, raw_weight: 0.43, normalized_weight: 0.48 },
      ],
    },
    {
      groundId: "g-chinnaswamy",
      windowId: "MORNING",
      estimatedAqi: 133.5,
      confidence: "MEDIUM",
      confidencePct: 58,
      verdict: "CAUTION",
      flags: ["HIGH_VARIANCE"],
      stations: [
        { station_id: "sim-g-chinnaswamy-1", distance_km: 0.55, age_hours: 0.5, aqi: 121.0, raw_weight: 0.7, normalized_weight: 0.49 },
        { station_id: "sim-g-chinnaswamy-2", distance_km: 2.1, age_hours: 0.7, aqi: 148.2, raw_weight: 0.38, normalized_weight: 0.51 },
      ],
    },
  ],
  EVENING: [
    {
      groundId: "g-wankhede",
      windowId: "EVENING",
      estimatedAqi: 143.2,
      confidence: "MEDIUM",
      confidencePct: 55,
      verdict: "CAUTION",
      flags: ["HIGH_VARIANCE"],
      stations: [
        { station_id: "sim-g-wankhede-1", distance_km: 0.42, age_hours: 0.25, aqi: 132.6, raw_weight: 0.79, normalized_weight: 0.5 },
        { station_id: "sim-g-wankhede-2", distance_km: 1.85, age_hours: 0.42, aqi: 158.9, raw_weight: 0.42, normalized_weight: 0.5 },
      ],
    },
    {
      groundId: "g-chinnaswamy",
      windowId: "EVENING",
      estimatedAqi: 164.7,
      confidence: "LOW",
      confidencePct: 38,
      verdict: "HOLD",
      flags: ["HIGH_VARIANCE", "STALE_DATA"],
      stations: [
        { station_id: "sim-g-chinnaswamy-1", distance_km: 0.55, age_hours: 0.5, aqi: 149.3, raw_weight: 0.68, normalized_weight: 0.47 },
        { station_id: "sim-g-chinnaswamy-2", distance_km: 2.1, age_hours: 3.4, aqi: 181.5, raw_weight: 0.21, normalized_weight: 0.53 },
      ],
    },
  ],
};

/** Per-session Effective AQI nudges so verdicts differ by intensity. */
const SESSION_AQI_ADJUSTMENT: Record<SessionType, number> = {
  FULL_MATCH_SIM: 6,
  HIGH_INTENSITY: 0,
  LIGHT_DRILLS: -12,
};

const VERDICT_BY_SESSION: Record<
  SessionType,
  (base: Recommendation["verdict"], effective: number) => Recommendation["verdict"]
> = {
  // Placeholder recomputation below keeps fixtures simple and deterministic.
  FULL_MATCH_SIM: (_b, e) => (e >= 150 ? "HOLD" : e >= 100 ? "CAUTION" : "GO"),
  HIGH_INTENSITY: (_b, e) => (e >= 175 ? "HOLD" : e >= 125 ? "CAUTION" : "GO"),
  LIGHT_DRILLS: (_b, e) => (e >= 200 ? "HOLD" : e >= 150 ? "CAUTION" : "GO"),
};

function buildRecommendation(
  spec: WindowSpec,
  sessionType: SessionType,
  practiceDate: string,
): Recommendation {
  const confidencePenalty =
    spec.confidence === "HIGH" ? 0 : spec.confidence === "MEDIUM" ? 15 : 30;
  const estimated = +(spec.estimatedAqi + SESSION_AQI_ADJUSTMENT[sessionType]).toFixed(1);
  const effective = +(estimated + confidencePenalty).toFixed(1);
  const verdict = VERDICT_BY_SESSION[sessionType](spec.verdict, effective);
  const [start, end] = windowBoundsISO(practiceDate, spec.windowId);
  const meta = getGroundMeta(spec.groundId);

  return {
    rank: 0, // assigned after sorting
    recommendation_id: `${spec.groundId}#${sessionType}#${practiceDate}#${spec.windowId}`,
    ground_id: spec.groundId,
    session_type: sessionType,
    window_id: spec.windowId,
    window_start: start,
    window_end: end,
    practice_date: practiceDate,
    timezone: TIMEZONE,
    estimated_aqi: estimated,
    confidence_penalty: confidencePenalty,
    effective_aqi: effective,
    confidence: spec.confidence,
    confidence_percentage: spec.confidencePct,
    verdict,
    flags: spec.flags,
    contributing_stations: spec.stations,
    data_mode: "SIMULATED",
    source_provider: SIMULATED_PROVIDER,
    source_timestamp: new Date().toISOString(),
    forecast_valid_from: start,
    forecast_valid_until: end,
    generated_at: new Date().toISOString(),
    explanation:
      `[SIMULATED] Window ${WINDOW_LABELS[spec.windowId]} (${WINDOW_TIMES[spec.windowId][0]}-${WINDOW_TIMES[spec.windowId][1]}) ` +
      `scored ${verdict} with Effective AQI ${effective.toFixed(1)} ` +
      `(Estimated ${estimated.toFixed(1)} + ${confidencePenalty} ${spec.confidence} confidence penalty) ` +
      `at ${meta.name}, ${meta.city}. Synthetic demonstration scenario — not a real measurement.`,
  };
}

/** Deterministic eligibility-tier ranking mirroring backend rank_grounds order. */
function rankRecommendations(recs: Recommendation[]): Recommendation[] {
  const tier = (v: Recommendation["verdict"]) =>
    v === "GO" || v === "CAUTION" ? 0 : v === "HOLD" ? 1 : 2;
  const verdictOrder = (v: Recommendation["verdict"]) =>
    v === "GO" ? 0 : v === "CAUTION" ? 1 : v === "HOLD" ? 2 : 3;
  const confOrder = (c: Recommendation["confidence"]) =>
    c === "HIGH" ? 0 : c === "MEDIUM" ? 1 : 2;
  return [...recs]
    .sort(
      (a, b) =>
        tier(a.verdict) - tier(b.verdict) ||
        (a.effective_aqi ?? Infinity) - (b.effective_aqi ?? Infinity) ||
        verdictOrder(a.verdict) - verdictOrder(b.verdict) ||
        confOrder(a.confidence) - confOrder(b.confidence) ||
        a.ground_id.localeCompare(b.ground_id),
    )
    .map((r, i) => ({ ...r, rank: i + 1 }));
}

/**
 * Mock implementation of GET /recommendations.
 * Returns deterministic SIMULATED window records for the requested practice
 * date — including past and future dates, so historical comparisons remain
 * reproducible. Time-aware elapsed/upcoming labeling is applied by the UI.
 */
export function mockGetRecommendations(
  params: GetRecommendationsParams,
): RecommendationsResponse {
  const sessionType = resolveSessionAlias(params.session);
  const practiceDate = params.date?.trim() || todayLocal();
  const requestedWindow = params.window ?? null;

  const windows = requestedWindow ? [requestedWindow] : WINDOW_ORDER;
  const records: Recommendation[] = [];

  for (const windowId of windows) {
    for (const spec of SCENARIOS[windowId]) {
      records.push(buildRecommendation(spec, sessionType, practiceDate));
    }
  }

  const ranked = rankRecommendations(records);
  const eligible = ranked.filter(
    (r) => r.verdict === "GO" || r.verdict === "CAUTION",
  );
  const best = eligible[0] ?? null;
  const excluded = ranked.filter(
    (r) => r.verdict !== "GO" && r.verdict !== "CAUTION",
  );

  return {
    session: params.session ?? "bowling",
    session_type: sessionType,
    filters: {
      date: params.date ?? null,
      window: requestedWindow,
      data_mode: (params.data_mode as DataMode | undefined) ?? null,
    },
    count: ranked.length,
    has_eligible_recommendation: best !== null,
    best_recommendation: best,
    selection_reason: best
      ? `Selected ${best.ground_id} (${best.window_id}) with lowest eligible Effective AQI (${best.effective_aqi?.toFixed(1)}) and ${best.verdict} verdict. [MOCK fixture]`
      : "No eligible recommendation available: all candidates are HOLD or UNVERIFIED.",
    excluded_count: excluded.length,
    excluded_recommendations: excluded.map((r) => ({
      recommendation_id: r.recommendation_id,
      ground_id: r.ground_id,
      window_id: r.window_id,
      verdict: r.verdict,
      reason: r.explanation,
    })),
    recommendations: ranked,
  };
}

/**
 * Mock implementation of POST /demo/stale-station.
 * Produces a deterministic before/after comparison for g-wankhede under
 * HIGH_INTENSITY. Purely illustrative — no DynamoDB records are touched.
 */
export function mockPostStaleStation(): StaleStationResponse {
  const sessionType: SessionType = "HIGH_INTENSITY";
  const groundId = "g-wankhede";
  const staleObserved = new Date(Date.now() - 4.5 * 3600 * 1000)
    .toISOString()
    .replace("+00:00", "Z");
  const originalObserved = new Date(Date.now() - 0.4 * 3600 * 1000)
    .toISOString()
    .replace("+00:00", "Z");

  const before = {
    rank: 1,
    confidence: "HIGH" as const,
    confidence_percentage: 84,
    verdict: "GO" as const,
    estimated_aqi: 117.8,
    confidence_penalty: 0,
    effective_aqi: 117.8,
    flags: [] as Recommendation["flags"],
  };
  const after = {
    rank: 2,
    confidence: "LOW" as const,
    confidence_percentage: 0,
    verdict: "UNVERIFIED" as const,
    estimated_aqi: null,
    confidence_penalty: null,
    effective_aqi: null,
    flags: ["STALE_DATA"] as Recommendation["flags"],
    previous_estimated_aqi: 117.8,
    stale_data_label: "Stale pre-simulation estimate (excluded from current AQI)",
  };

  const rankingRow = (
    rank: number,
    gid: string,
    verdict: Recommendation["verdict"],
    confidence: Recommendation["confidence"],
    pct: number,
    estimated: number | null,
    penalty: number | null,
    effective: number | null,
  ) => ({
    rank,
    ground_id: gid,
    verdict,
    confidence,
    confidence_percentage: pct,
    estimated_aqi: estimated,
    confidence_penalty: penalty,
    effective_aqi: effective,
  });

  return {
    simulated: true,
    simulation_notice:
      "[MOCK] Simulated in-memory stale-station scenario for local demo. " +
      "No DynamoDB records were read or modified.",
    ground_id: groundId,
    session: "bowling",
    session_type: sessionType,
    affected_station: {
      station_id: "sim-g-wankhede-1",
      distance_km: 0.42,
      original_observed_at: originalObserved,
      simulated_observed_at: staleObserved,
      simulated_age_hours: 4.5,
    },
    before,
    after,
    ranking_before: [
      rankingRow(1, "g-wankhede", "GO", "HIGH", 84, 117.8, 0, 117.8),
      rankingRow(2, "g-chinnaswamy", "CAUTION", "MEDIUM", 58, 133.5, 15, 148.5),
    ],
    ranking_after: [
      rankingRow(1, "g-chinnaswamy", "CAUTION", "MEDIUM", 58, 133.5, 15, 148.5),
      rankingRow(2, "g-wankhede", "UNVERIFIED", "LOW", 0, null, null, null),
    ],
  };
}
