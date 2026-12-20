import { useState } from "react";
import {
  FlaskConical,
  Loader2,
  TriangleAlert,
  ArrowRight,
  RadioTower,
  ShieldCheck,
  Gauge,
  Stamp,
  Trophy,
} from "lucide-react";
import type { ApiSessionAlias, StaleStationResponse } from "../types/api";
import { fetchStaleStationDemo, type FetchResult } from "../lib/dataSource";
import { getGroundDisplayName } from "../lib/groundMeta";
import { formatAqi, formatDateTime, formatConfidencePct } from "../lib/format";
import { SectionCard, VerdictPill } from "./ui";

const SESSION_OPTIONS: { value: ApiSessionAlias; label: string }[] = [
  { value: "bowling", label: "Bowling / High Intensity" },
  { value: "match", label: "Match Simulation" },
  { value: "fielding", label: "Fielding / Light Drills" },
];

const GROUND_OPTIONS = [
  { value: "", label: "Auto (first ground)" },
  { value: "g-wankhede", label: "Wankhede Stadium" },
  { value: "g-chinnaswamy", label: "M. Chinnaswamy Stadium" },
];

const selectClass =
  "rounded-lg border border-navy-200 bg-white px-3.5 py-2.5 text-[15px] font-medium text-navy-900 shadow-sm transition focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/30";

function SnapshotCard({
  title,
  snap,
  accent,
}: {
  title: string;
  snap: StaleStationResponse["before"];
  accent: "before" | "after";
}) {
  const ring = accent === "before" ? "border-sky-300" : "border-coral/60";
  const chip =
    accent === "before"
      ? "bg-sky-100 text-sky-800"
      : "bg-coral-soft text-coral";
  return (
    <div className={`rounded-2xl border-2 bg-white p-6 ${ring}`}>
      <div className="flex items-center justify-between">
        <span className={`rounded-full px-2.5 py-0.5 text-xs font-bold uppercase tracking-[0.14em] ${chip}`}>
          {title}
        </span>
        <span className="text-[13px] font-bold text-ink-muted">rank #{snap.rank}</span>
      </div>
      <div className="mt-3">
        <VerdictPill verdict={snap.verdict} large />
      </div>
      <div className="mt-4 grid grid-cols-3 gap-2 text-center">
        {[
          ["Est. AQI", formatAqi(snap.estimated_aqi)],
          ["Penalty", snap.confidence_penalty === null ? "—" : `+${snap.confidence_penalty}`],
          ["Eff. AQI", formatAqi(snap.effective_aqi)],
        ].map(([label, value]) => (
          <div key={label} className="rounded-xl bg-navy-50 py-2.5 ring-1 ring-navy-100">
            <div className="text-[11px] font-bold uppercase text-ink-muted">{label}</div>
            <div className="text-lg font-extrabold tabular-nums text-navy-900">{value}</div>
          </div>
        ))}
      </div>
      <div className="mt-3 text-[13px] text-ink-muted">
        {snap.confidence} confidence ·{" "}
        <span className="font-bold tabular-nums text-navy-800">
          {formatConfidencePct(snap.confidence_percentage)}
        </span>
      </div>
      {snap.stale_data_label && (
        <p className="mt-2 rounded-lg bg-amber-50 px-3 py-2 text-[13px] font-medium text-amber-800 ring-1 ring-amber-200">
          {snap.stale_data_label}
          {snap.previous_estimated_aqi != null &&
            ` (was ${formatAqi(snap.previous_estimated_aqi)})`}
        </p>
      )}
      {snap.flags.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1">
          {snap.flags.map((f) => (
            <span key={f} className="rounded bg-navy-100 px-2 py-0.5 text-[11px] font-bold uppercase tracking-wide text-navy-600">
              {f}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

function RankingList({
  title,
  rows,
}: {
  title: string;
  rows: StaleStationResponse["ranking_before"];
}) {
  return (
    <div className="rounded-xl border border-navy-100 bg-white p-5">
      <h5 className="mb-2.5 text-xs font-bold uppercase tracking-[0.14em] text-ink-muted">
        {title}
      </h5>
      <ul className="space-y-1.5">
        {rows.map((r) => (
          <li key={r.ground_id} className="flex items-center justify-between text-[13px]">
            <span className="font-semibold text-[15px] text-navy-800">
              #{r.rank} {getGroundDisplayName(r.ground_id)}
            </span>
            <span className="flex items-center gap-2">
              <span className="tabular-nums text-ink-muted">{formatAqi(r.effective_aqi)}</span>
              <VerdictPill verdict={r.verdict} />
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Visual causal chain: station stale → evidence ↓ → confidence ↓ → AQI → verdict/rank. */
function CausalChain({ data }: { data: StaleStationResponse }) {
  const aqiWithheld = data.after.estimated_aqi === null;
  const steps = [
    {
      icon: <RadioTower className="h-4 w-4" />,
      title: "Station goes stale",
      body: `${data.affected_station.station_id} simulated at ${data.affected_station.simulated_age_hours}h old`,
      tone: "bg-coral-soft text-coral",
    },
    {
      icon: <ShieldCheck className="h-4 w-4" />,
      title: "Evidence quality drops",
      body: aqiWithheld
        ? "No fresh stations remain for this ground"
        : "Remaining fresh stations still contribute",
      tone: "bg-amber-100 text-amber-700",
    },
    {
      icon: <Gauge className="h-4 w-4" />,
      title: "Confidence reduced",
      body: `${data.before.confidence} ${formatConfidencePct(data.before.confidence_percentage)} → ${data.after.confidence} ${formatConfidencePct(data.after.confidence_percentage)}`,
      tone: "bg-grape-soft text-grape",
    },
    {
      icon: <Stamp className="h-4 w-4" />,
      title: "AQI estimate",
      body: aqiWithheld
        ? `${formatAqi(data.before.effective_aqi)} → withheld (—)`
        : `${formatAqi(data.before.effective_aqi)} → ${formatAqi(data.after.effective_aqi)}`,
      tone: aqiWithheld ? "bg-coral-soft text-coral" : "bg-accent-soft text-accent-dark",
    },
    {
      icon: <Trophy className="h-4 w-4" />,
      title: "Verdict & rank",
      body: `${data.before.verdict} #${data.before.rank} → ${data.after.verdict} #${data.after.rank}`,
      tone: "bg-navy-100 text-navy-700",
    },
  ];

  return (
    <div className="rounded-2xl border border-navy-100 bg-white p-6">
      <h4 className="mb-4 text-xs font-bold uppercase tracking-[0.14em] text-ink-muted">
        The causal chain
      </h4>
      <ol className="flex flex-col gap-2 md:flex-row md:items-stretch">
        {steps.map((s, i) => (
          <li key={s.title} className="flex flex-1 items-center gap-2 md:flex-col md:items-start">
            <div className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl ${s.tone}`}>
              {s.icon}
            </div>
            <div className="min-w-0 flex-1 md:mt-2">
              <div className="text-[15px] font-bold text-navy-900">
                {i + 1}. {s.title}
              </div>
              <div className="mt-0.5 text-[13px] leading-snug text-ink-muted">{s.body}</div>
            </div>
            {i < steps.length - 1 && (
              <ArrowRight className="hidden h-4 w-4 shrink-0 text-navy-300 md:block" />
            )}
          </li>
        ))}
      </ol>
    </div>
  );
}

export default function StaleStationDemo() {
  const [groundId, setGroundId] = useState("");
  const [session, setSession] = useState<ApiSessionAlias>("bowling");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<FetchResult<StaleStationResponse> | null>(null);
  const [error, setError] = useState<string | null>(null);

  const run = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchStaleStationDemo({
        ground_id: groundId || undefined,
        session,
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Simulation failed.");
    } finally {
      setLoading(false);
    }
  };

  const data = result?.data ?? null;

  return (
    <SectionCard
      id="demo"
      title="Stale-Station Demonstration"
      subtitle="Simulates one nearest station's observation going stale (in-memory only) and shows how confidence-aware scoring responds."
      actions={
        result && (
          <span
            className={`rounded-full px-2.5 py-1 text-[11px] font-bold uppercase tracking-wide ${
              result.source === "live"
                ? "bg-accent-soft text-accent-dark"
                : "bg-amber-100 text-amber-800"
            }`}
          >
            {result.source === "live" ? "Live API simulation" : "Mock simulation"}
          </span>
        )
      }
    >
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-[11px] font-bold uppercase tracking-[0.14em] text-ink-muted">
          Ground
          <select className={selectClass} value={groundId} onChange={(e) => setGroundId(e.target.value)}>
            {GROUND_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>{o.label}</option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-[11px] font-bold uppercase tracking-[0.14em] text-ink-muted">
          Session
          <select className={selectClass} value={session} onChange={(e) => setSession(e.target.value as ApiSessionAlias)}>
            {SESSION_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>{o.label}</option>
            ))}
          </select>
        </label>
        <button
          onClick={run}
          disabled={loading}
          className="inline-flex items-center gap-2 rounded-xl bg-navy-900 px-6 py-3 text-[15px] font-bold text-white shadow-md transition hover:bg-navy-800 disabled:opacity-50"
        >
          {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <FlaskConical className="h-4 w-4 text-accent" />}
          {loading ? "Simulating…" : "Simulate stale station"}
        </button>
      </div>

      {error && (
        <div className="mt-4 flex items-start gap-2 rounded-xl border border-coral/40 bg-coral-soft px-4 py-3 text-[15px] text-coral">
          <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" />
          {error}
        </div>
      )}

      {result?.fallbackReason && (
        <p className="mt-3 rounded-xl bg-amber-50 px-4 py-3 text-[13px] font-medium text-amber-800 ring-1 ring-amber-200">
          {result.fallbackReason}
        </p>
      )}

      {data && (
        <div className="mt-6 space-y-5">
          <div className="rounded-xl border border-sky-200 bg-sky-50 px-4 py-3 text-[13px] font-medium text-sky-900">
            {data.simulation_notice}
          </div>

          <CausalChain data={data} />

          <div className="grid gap-4 md:grid-cols-2">
            <SnapshotCard title="Before" snap={data.before} accent="before" />
            <SnapshotCard title="After" snap={data.after} accent="after" />
          </div>

          <div className="rounded-xl border border-navy-100 bg-navy-50/60 px-5 py-3.5 text-[13px] text-ink-muted">
            <span className="font-bold text-navy-800">Affected station:</span>{" "}
            <span className="font-mono">{data.affected_station.station_id}</span> ·{" "}
            {data.affected_station.distance_km.toFixed(2)} km · observed{" "}
            {formatDateTime(data.affected_station.original_observed_at)} → simulated{" "}
            {formatDateTime(data.affected_station.simulated_observed_at)} (
            {data.affected_station.simulated_age_hours}h old)
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            <RankingList title="Ranking before" rows={data.ranking_before} />
            <RankingList title="Ranking after" rows={data.ranking_after} />
          </div>
        </div>
      )}
    </SectionCard>
  );
}
