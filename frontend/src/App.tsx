import { useCallback, useEffect, useMemo, useState } from "react";
import Sidebar from "./components/Sidebar";
import Header from "./components/Header";
import Controls from "./components/Controls";
import BestRecommendationCard from "./components/BestRecommendationCard";
import ConfidenceCard from "./components/ConfidenceCard";
import { CoverageCard, WindowAnalysisCard, FreshnessCard } from "./components/SideCards";
import WindowComparison from "./components/WindowComparison";
import ComparisonTabs from "./components/ComparisonTabs";
import StaleStationDemo from "./components/StaleStationDemo";
import CaptainAdvisory from "./components/CaptainAdvisory";
import DisclaimerFooter from "./components/DisclaimerFooter";
import { SectionCard } from "./components/ui";
import { fetchRecommendations, type DataSource, type FetchResult } from "./lib/dataSource";
import { isRecommendationElapsed } from "./lib/windows";
import { getGroundMeta } from "./lib/groundMeta";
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

type CompareTab = "grounds" | "stations";

function todayLocal(): string {
  return new Date().toLocaleDateString("en-CA");
}

function Skeleton({ className = "h-40" }: { className?: string }) {
  return (
    <div
      className={`animate-pulse rounded-3xl border border-navy-100 bg-white ${className}`}
    />
  );
}

export default function App() {
  const [session, setSession] = useState<ApiSessionAlias>("bowling");
  const [date, setDate] = useState(todayLocal());
  const [windowId, setWindowId] = useState<WindowId | "">("");
  const [query, setQuery] = useState("");
  const [compareTab, setCompareTab] = useState<CompareTab>("grounds");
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

  const navigate = useCallback(
    (id: string) => {
      setActiveSection(id);
      if (id === "grounds" || id === "stations") {
        setCompareTab(id);
        document.getElementById("compare")?.scrollIntoView({ behavior: "smooth", block: "start" });
        return;
      }
      document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
    },
    [],
  );

  const recommendations = useMemo(() => result?.data.recommendations ?? [], [result]);

  const visible = useMemo(
    () =>
      windowId === ""
        ? recommendations
        : recommendations.filter((r) => r.window_id === windowId),
    [recommendations, windowId],
  );

  // Search filter across ground name, id and window.
  const searched = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return visible;
    return visible.filter((r) => {
      const meta = getGroundMeta(r.ground_id);
      return (
        r.ground_id.toLowerCase().includes(q) ||
        meta.name.toLowerCase().includes(q) ||
        meta.city.toLowerCase().includes(q) ||
        (r.window_id ?? "").toLowerCase().includes(q)
      );
    });
  }, [visible, query]);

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

  // Fallback confidence for the donut when no eligible pick exists.
  const fallbackConfidence = useMemo(() => {
    if (best) return null;
    const upcoming = visible.filter((r) => !isRecommendationElapsed(r));
    return upcoming.length
      ? Math.max(...upcoming.map((r) => r.confidence_percentage))
      : null;
  }, [best, visible]);

  const sessionType: SessionType = result?.data.session_type ?? "HIGH_INTENSITY";

  return (
    <div className="min-h-screen bg-canvas">
      <Sidebar active={activeSection} onNavigate={navigate} />

      {/* Workspace card */}
      <div className="lg:pl-[4.5rem]">
        <div className="mx-auto w-full max-w-[1440px] px-4 py-6 sm:px-8 lg:px-12 lg:py-8">
          <div className="rounded-[2rem] bg-[#fbfaf7] p-5 shadow-[0_2px_40px_-12px_rgb(23_32_51/0.15)] ring-1 ring-navy-900/5 sm:p-8 lg:p-10">
            <Header
              source={source}
              result={result}
              fallbackReason={result?.fallbackReason}
              onRefresh={() => setNonce((n) => n + 1)}
              refreshing={loading}
              practiceDate={date || "today"}
              query={query}
              onQueryChange={setQuery}
            />

            <div className="mt-8">
              <Controls
                session={session}
                onSessionChange={setSession}
                date={date}
                onDateChange={setDate}
                windowId={windowId}
                onWindowChange={setWindowId}
              />
            </div>

            {loading && (
              <div className="mt-8 space-y-8">
                <div className="grid gap-6 xl:grid-cols-12">
                  <Skeleton className="h-72 xl:col-span-5" />
                  <Skeleton className="h-72 xl:col-span-4" />
                  <div className="space-y-5 xl:col-span-3">
                    <Skeleton className="h-44" />
                    <Skeleton className="h-52" />
                    <Skeleton className="h-40" />
                  </div>
                </div>
                <Skeleton className="h-56" />
                <Skeleton className="h-72" />
              </div>
            )}

            {!loading && error && (
              <div className="mt-6 rounded-3xl border border-coral/40 bg-rose-soft px-6 py-5 text-sm text-coral">
                <span className="font-bold">Failed to load recommendations:</span> {error}
                {" "}Check that VITE_API_URL points at a deployed API endpoint, or unset it to
                use bundled mock fixtures.
              </div>
            )}

            {!loading && !error && result && (
              <div className="mt-6 space-y-10">
                {/* MAIN ANALYTICS GRID */}
                <section id="overview" className="scroll-mt-24">
                  <div className="grid gap-6 xl:grid-cols-12">
                    {/* LEFT — best practice window hero */}
                    <div className="xl:col-span-5">
                      {best ? (
                        <BestRecommendationCard
                          best={best}
                          sessionLabel={SESSION_TYPE_LABELS[sessionType]}
                        />
                      ) : (
                        <div className="flex h-full min-h-64 flex-col items-center justify-center rounded-3xl border-2 border-dashed border-navy-200 bg-white/70 p-8 text-center">
                          <p className="text-sm font-bold text-navy-800">
                            {allEligibleElapsed
                              ? "No upcoming practice window"
                              : "No eligible recommendation"}
                          </p>
                          <p className="mx-auto mt-1.5 max-w-sm text-[13px] leading-relaxed text-ink-muted">
                            {allEligibleElapsed
                              ? `All eligible windows for ${date || "today"} have already elapsed (Asia/Kolkata). See the historical comparison below, or choose a future date.`
                              : result.data.selection_reason}
                          </p>
                        </div>
                      )}
                    </div>

                    {/* CENTRE — confidence */}
                    <div className="xl:col-span-3">
                      <ConfidenceCard best={best} fallbackConfidence={fallbackConfidence} />
                    </div>

                    {/* RIGHT — stacked cards */}
                    <div className="space-y-5 xl:col-span-4">
                      <CoverageCard recommendations={recommendations} />
                      <WindowAnalysisCard
                        recommendations={recommendations}
                        practiceDate={date || "today"}
                      />
                      <FreshnessCard recommendations={recommendations} />
                    </div>
                  </div>
                </section>

                {/* PRACTICE WINDOWS — detailed comparison */}
                <SectionCard
                  id="windows"
                  title="Practice-Window Comparison"
                  subtitle="Best eligible (ground, window) candidate per window. Elapsed windows are muted; current observations are never substituted for forecasts."
                >
                  <WindowComparison
                    recommendations={recommendations}
                    practiceDate={date || "today"}
                  />
                </SectionCard>

                {/* TABBED COMPARISON + STATION EVIDENCE */}
                <ComparisonTabs
                  recommendations={recommendations}
                  searched={searched}
                  tab={compareTab}
                  onTabChange={setCompareTab}
                />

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
              </div>
            )}
          </div>
        </div>

        <DisclaimerFooter />
      </div>
    </div>
  );
}
