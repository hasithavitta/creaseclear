/**
 * Data-source orchestration.
 *
 * Rules enforced here:
 *  - LIVE is only reported when the real API request succeeds AND returns a
 *    payload that validates against the expected envelope.
 *  - MOCK fixtures are returned only as a whole-response fallback — live and
 *    mock records are never merged.
 *  - Every result carries `source: "live" | "mock"` so the UI can badge it.
 */

import { getRecommendations, postDemoStaleStation, ApiRequestError } from "./apiClient";
import { mockGetRecommendations, mockPostStaleStation } from "./mockData";
import type {
  GetRecommendationsParams,
  RecommendationsResponse,
  StaleStationRequest,
  StaleStationResponse,
} from "../types/api";

export type DataSource = "live" | "mock";

export interface FetchResult<T> {
  data: T;
  source: DataSource;
  fetchedAt: string;
  /** Human-readable reason when falling back to mock data. */
  fallbackReason?: string;
}

function apiBaseUrl(): string | null {
  const url = import.meta.env.VITE_API_URL?.trim();
  return url ? url.replace(/\/+$/, "") : null;
}

function mockAllowed(): boolean {
  return import.meta.env.VITE_USE_MOCK !== "false";
}

function isRecommendationsResponse(value: unknown): value is RecommendationsResponse {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    Array.isArray(v.recommendations) &&
    typeof v.count === "number" &&
    typeof v.has_eligible_recommendation === "boolean"
  );
}

function isStaleStationResponse(value: unknown): value is StaleStationResponse {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    v.simulated === true &&
    typeof v.ground_id === "string" &&
    typeof v.before === "object" &&
    v.before !== null &&
    typeof v.after === "object" &&
    v.after !== null
  );
}

export async function fetchRecommendations(
  params: GetRecommendationsParams,
): Promise<FetchResult<RecommendationsResponse>> {
  const baseUrl = apiBaseUrl();
  if (!baseUrl) {
    if (!mockAllowed()) {
      throw new ApiRequestError(
        "VITE_API_URL is not configured and mock data is disabled (VITE_USE_MOCK=false).",
      );
    }
    return {
      data: mockGetRecommendations(params),
      source: "mock",
      fetchedAt: new Date().toISOString(),
      fallbackReason: "VITE_API_URL is not configured — showing bundled mock fixtures.",
    };
  }

  try {
    const raw = await getRecommendations(baseUrl, params);
    if (!isRecommendationsResponse(raw)) {
      throw new ApiRequestError("API response did not match expected schema.");
    }
    return { data: raw, source: "live", fetchedAt: new Date().toISOString() };
  } catch (err) {
    const reason =
      err instanceof ApiRequestError ? err.message : "Network request failed.";
    if (!mockAllowed()) throw err;
    return {
      data: mockGetRecommendations(params),
      source: "mock",
      fetchedAt: new Date().toISOString(),
      fallbackReason: `Live API unavailable (${reason}) — showing bundled mock fixtures.`,
    };
  }
}

export async function fetchStaleStationDemo(
  request: StaleStationRequest,
): Promise<FetchResult<StaleStationResponse>> {
  const baseUrl = apiBaseUrl();
  if (!baseUrl) {
    if (!mockAllowed()) {
      throw new ApiRequestError(
        "VITE_API_URL is not configured and mock data is disabled (VITE_USE_MOCK=false).",
      );
    }
    return {
      data: mockPostStaleStation(),
      source: "mock",
      fetchedAt: new Date().toISOString(),
      fallbackReason: "VITE_API_URL is not configured — showing mock stale-station demo.",
    };
  }

  try {
    const raw = await postDemoStaleStation(baseUrl, request);
    if (!isStaleStationResponse(raw)) {
      throw new ApiRequestError("API response did not match expected schema.");
    }
    return { data: raw, source: "live", fetchedAt: new Date().toISOString() };
  } catch (err) {
    const reason =
      err instanceof ApiRequestError ? err.message : "Network request failed.";
    if (!mockAllowed()) throw err;
    return {
      data: mockPostStaleStation(),
      source: "mock",
      fetchedAt: new Date().toISOString(),
      fallbackReason: `Live API unavailable (${reason}) — showing mock stale-station demo. No DynamoDB records were modified.`,
    };
  }
}
