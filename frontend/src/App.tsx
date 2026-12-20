import { useCallback, useEffect, useMemo, useState } from "react";
import Sidebar from "./components/Sidebar";
import Header from "./components/Header";
import Controls from "./components/Controls";
import KpiOverview from "./components/KpiOverview";
import BestRecommendationCard from "./components/BestRecommendationCard";
import RecommendationsTable from "./components/RecommendationsTable";
import WindowComparison from "./components/WindowComparison";
import StationEvidence from "./components/StationEvidence";
import StaleStationDemo from "./components/StaleStationDemo";
import CaptainAdvisory from "./components/CaptainAdvisory";
import DisclaimerFooter from "./components/DisclaimerFooter";
import { SectionCard } from "./components/ui";
import { fetchRecommendations, type DataSource, type FetchResult } from "./lib/dataSource";
import { isRecommendationElapsed } from "./lib/windows";
import type {
  ApiSessionAlias,
  RecommendationsResponse,
  SessionType,
  WindowId,
} from "./types/api";

const SESSION_TYPE_LABELS: Record<SessionType, string> = {
  FULL_MATCH_SIM: "match simulation",
  HIGH_INTENSITY: "high-intensity training (bowling)",
  LIGHT_DRILLS: "light drills / fielding",
};

function todayLocal(): string {
  return new Date().toLocaleDateString("en-CA");
}

function Skeleton({ className = "h-40" }: { className?: string }) {
  return (
    <div
      className={`animate-pulse rounded-2xl border border-navy-100 bg-white ${className}`}
    />
  );
}

export default function App() {
  const [session, setSession] = useState<ApiSessionAlias>("bowling");
  const [date, setDate] = useState(todayLocal());
  const [windowId, setWindowId] = useState<WindowId | "">("");
  const [result, setResult] = useState<FetchResult<RecommendationsResponse> | null>(null);
  const [source, setSource] = useState<DataSource>("mock");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);
  const [activeSection, setActiveSection] = useState("overview");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchRecommendations({ session, date: date || undefined });
      setResult(res);
      setSource(res.source);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load recommendations.");
    } finally {
      setLoading(false);
    }
  }, [session, date]);

  useEffect(() => {
    void load();
  }, [load, nonce]);

  const navigate = useCallback((id: string) => {
    setActiveSection(id);
    document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, []);

  const recommendations = useMemo(() => result?.data.recommendations ?? [], [result]);

  const visible = useMemo(
    () =>
      windowId === ""
        ? recommendations
        : recommendations.filter((r) => r.window_id === windowId),
    [recommendations, windowId],
  );

  // Best eligible pick among UPCOMING windows only — elapsed windows are
  // never presented as upcoming recommendations.
  const best = useMemo(() => {
    const upcoming = visible.filter((r) => !isRecommendationElapsed(r));
    return upcoming.find((r) => r.verdict === "GO" || r.verdict === "CAUTION") ?? null;
  }, [visible]);

  const allEligibleElapsed = useMemo(() => {
    if (best !== null || visible.length === 0) return false;
    return visible.some(
      (r) =>
        (r.verdict === "GO" || r.verdict === "CAUTION") &&
        isRecommendationElapsed(r),
    );
  }, [best, visible]);

  const sessionType: SessionType = result?.data.session_type ?? "HIGH_INTENSITY";

  return (
    <div className="min-h-screen bg-canvas">
      <Sidebar active={activeSection} onNavigate={navigate} />

      <div className="lg:pl-60">
        <main className="mx-auto w-full max-w-6xl space-y-6 px-4 py-6 sm:px-6 lg:px-10 lg:py-8">
          <Header
            source={source}
            result={result}
            fallbackReason={result?.fallbackReason}
            onRefresh={() => setNonce((n) => n + 1)}
            refreshing={loading}
            practiceDate={date || "today"}
          />

          <Controls
            session={session}
            onSessionChange={setSession}
            date={date}
            onDateChange={setDate}
            windowId={windowId}
            onWindowChange={setWindowId}
          />

          {loading && (
            <div className="space-y-6">
              <Skeleton className="h-24" />
              <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
                {[0, 1, 2, 3].map((i) => (
                  <Skeleton key={i} className="h-24" />
                ))}
              </div>
              <Skeleton className="h-56" />
              <Skeleton className="h-64" />
            </div>
          )}

          {!loading && error && (
            <div className="rounded-2xl border border-coral/40 bg-coral-soft px-6 py-5 text-sm text-coral">
              <span className="font-bold">Failed to load recommendations:</span> {error}
              {" "}Check that VITE_API_URL points at a deployed API endpoint, or unset it to
              use bundled mock fixtures.
            </div>
          )}

          {!loading && !error && result && (
            <>
              {/* OVERVIEW */}
              <section id="overview" className="scroll-mt-24 space-y-6">
                <KpiOverview recommendations={recommendations} />
                {best ? (
                  <BestRecommendationCard
                    best={best}
                    sessionLabel={SESSION_TYPE_LABELS[sessionType]}
                  />
                ) : (
                  <div className="rounded-2xl border-2 border-dashed border-navy-200 bg-white/60 p-8 text-center">
                    <p className="text-sm font-bold text-navy-800">
                      {allEligibleElapsed
                        ? "No upcoming practice window"
                        : "No eligible recommendation"}
                    </p>
                    <p className="mx-auto mt-1 max-w-lg text-xs text-ink-muted">
                      {allEligibleElapsed
                        ? `All eligible windows for ${date || "today"} have already elapsed (Asia/Kolkata). See the historical comparison below, or choose a future date.`
                        : result.data.selection_reason}
                    </p>
                  </div>
                )}
              </section>

              {/* PRACTICE WINDOWS */}
              <SectionCard
                id="windows"
                title="Practice-Window Comparison"
                subtitle="Best eligible (ground, window) candidate per window for the selected session. Elapsed windows are muted; current observations are never substituted for forecasts."
              >
                <WindowComparison
                  recommendations={recommendations}
                  practiceDate={date || "today"}
                />
              </SectionCard>

              {/* GROUND COMPARISON */}
              <SectionCard
                id="grounds"
                title="Ground Comparison"
                subtitle={
                  windowId === ""
                    ? `All scored records for ${result.data.session} — ranked by eligibility tier, then Effective AQI. Click a row for provenance.`
                    : `Records for window ${windowId.replace(/_/g, " ")} only. Click a row for provenance.`
                }
              >
                <RecommendationsTable recommendations={visible} />
              </SectionCard>

              {/* STATION EVIDENCE */}
              <StationEvidence recommendations={visible} />

              {/* STALE-STATION DEMO */}
              <StaleStationDemo />

              {/* CAPTAIN ADVISORY */}
              <CaptainAdvisory
                best={best}
                blockedReason={
                  allEligibleElapsed
                    ? "Every eligible window has already elapsed for the selected date."
                    : undefined
                }
                sessionLabel={SESSION_TYPE_LABELS[sessionType]}
                practiceDate={date || "today"}
              />
            </>
          )}
        </main>

        <DisclaimerFooter />
      </div>
    </div>
  );
}
