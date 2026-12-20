import type { ApiErrorPayload, GetRecommendationsParams, StaleStationRequest, StaleStationResponse } from "../types/api";

const DEFAULT_TIMEOUT_MS = 8000;

export class ApiRequestError extends Error {
  constructor(
    message: string,
    public readonly status?: number,
  ) {
    super(message);
    this.name = "ApiRequestError";
  }
}

async function request<T>(
  baseUrl: string,
  path: string,
  init: RequestInit = {},
  timeoutMs = DEFAULT_TIMEOUT_MS,
): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(`${baseUrl}${path}`, {
      ...init,
      signal: controller.signal,
      headers: { "Content-Type": "application/json", ...init.headers },
    });
    const text = await response.text();
    let payload: unknown = null;
    if (text) {
      try {
        payload = JSON.parse(text);
      } catch {
        payload = null;
      }
    }
    if (!response.ok) {
      const message =
        (payload as ApiErrorPayload | null)?.error ??
        `Request failed with status ${response.status}`;
      throw new ApiRequestError(message, response.status);
    }
    if (payload === null) {
      throw new ApiRequestError("Empty or non-JSON response body.");
    }
    return payload as T;
  } catch (err) {
    if (err instanceof ApiRequestError) throw err;
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new ApiRequestError(`Request timed out after ${timeoutMs}ms.`);
    }
    throw new ApiRequestError(
      err instanceof Error ? err.message : "Network request failed.",
    );
  } finally {
    clearTimeout(timer);
  }
}

export function getRecommendations(
  baseUrl: string,
  params: GetRecommendationsParams = {},
): Promise<unknown> {
  const search = new URLSearchParams();
  if (params.session) search.set("session", params.session);
  if (params.date) search.set("date", params.date);
  if (params.window) search.set("window", params.window);
  if (params.data_mode) search.set("data_mode", params.data_mode);
  const qs = search.toString();
  return request<unknown>(baseUrl, `/recommendations${qs ? `?${qs}` : ""}`, {
    method: "GET",
  });
}

export function postDemoStaleStation(
  baseUrl: string,
  body: StaleStationRequest,
): Promise<StaleStationResponse> {
  return request<StaleStationResponse>(baseUrl, "/demo/stale-station", {
    method: "POST",
    body: JSON.stringify(body),
  });
}
