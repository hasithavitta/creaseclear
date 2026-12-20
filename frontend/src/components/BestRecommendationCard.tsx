import { useState } from "react";
import { MapPin, Clock3, ShieldCheck, RadioTower, Trophy, ChevronDown } from "lucide-react";
import type { Recommendation } from "../types/api";
import { getGroundDisplayName, getGroundMeta } from "../lib/groundMeta";
import { formatAqi, formatConfidencePct, formatWindowRange, formatAgeHours } from "../lib/format";
import { DataModeBadge } from "./ui";

const VERDICT_CHIP: Record<Recommendation["verdict"], string> = {
  GO: "bg-white/95 text-emerald-700",
  CAUTION: "bg-white/95 text-amber-700",
  HOLD: "bg-white/95 text-rose-700",
  UNVERIFIED: "bg-white/80 text-slate-600",
};

interface Props {
  best: Recommendation;
  sessionLabel: string;
}

export default function BestRecommendationCard({ best, sessionLabel }: Props) {
  const [whyOpen, setWhyOpen] = useState(false);
  const meta = getGroundMeta(best.ground_id);
  const windowLabel =
    best.window_id?.replace(/_/g, " ").toLowerCase() ?? "current conditions";
  const freshest = best.contributing_stations.length
    ? Math.min(...best.contributing_stations.map((s) => s.age_hours))
    : null;

  // Mini comparison bars — actual Est vs Effective AQI values only.
  const maxAqi = Math.max(best.estimated_aqi ?? 0, best.effective_aqi ?? 0, 1);

  const groundName = getGroundDisplayName(best.ground_id);
  const windowText = best.window_start && best.window_end
    ? `${windowLabel} · ${formatWindowRange(best.window_start, best.window_end)}`
    : windowLabel;

  // Plain-language takeaway; never oversells unverified/stale evidence.
  const insightSummary =
    best.verdict === "UNVERIFIED" || best.flags.includes("NO_VALID_DATA")
      ? `Evidence for ${groundName} is insufficient right now — treat this window as unverified rather than a go-ahead.`
      : best.verdict === "HOLD"
        ? `${groundName} is not suitable for ${sessionLabel} this window — air quality is too poor (verdict HOLD).`
        : `${groundName} is the strongest option for ${sessionLabel}: verdict ${best.verdict} at Effective AQI ${formatAqi(best.effective_aqi)}.`;

  const insightStats = [
    { label: "Window", value: windowText },
    { label: "Effective AQI", value: formatAqi(best.effective_aqi) },
    {
      label: "Confidence",
      value: `${best.confidence} · ${formatConfidencePct(best.confidence_percentage)}`,
    },
    { label: "Freshest station", value: formatAgeHours(freshest) },
  ];

  return (
    <div className="relative overflow-hidden rounded-[2rem] bg-[linear-gradient(135deg,#F07878_0%,#F4A07E_48%,#F6BFC9_100%)] p-7 text-white shadow-[0_20px_48px_-16px_rgb(240_120_120/0.55)] lg:p-9">
      {/* decorative blobs */}
      <div className="pointer-events-none absolute -right-10 -top-14 h-44 w-44 rounded-full bg-white/15 blur-2xl" />
      <div className="pointer-events-none absolute -bottom-16 right-24 h-40 w-40 rounded-full bg-white/10 blur-2xl" />

      <div className="relative">
        <div className="flex items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.18em] text-white/85">
              <Trophy className="h-4 w-4" />
              Best practice window
            </div>
            <h3 className="font-display mt-2.5 text-[36px] font-semibold leading-tight tracking-tight">
              {getGroundDisplayName(best.ground_id)}
            </h3>
            <p className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[15px] font-medium text-white/90">
              <span className="inline-flex items-center gap-1">
                <MapPin className="h-3 w-3" />
                {meta.city || "—"}
              </span>
              <span className="inline-flex items-center gap-1 capitalize">
                <Clock3 className="h-3 w-3" />
                {windowLabel}
                {best.window_start && best.window_end && (
                  <> · {formatWindowRange(best.window_start, best.window_end)}</>
                )}
              </span>
              {best.practice_date && <span>· {best.practice_date}</span>}
            </p>
          </div>
          <div className="flex flex-col items-end gap-1.5">
            <span className={`rounded-full px-4 py-1.5 text-sm font-extrabold uppercase tracking-wide ${VERDICT_CHIP[best.verdict]}`}>
              {best.verdict}
            </span>
            <DataModeBadge mode={best.data_mode} />
          </div>
        </div>

        <div className="mt-6 flex items-end justify-between gap-4">
          <div>
            <div className="text-xs font-bold uppercase tracking-wider text-white/75">
              Effective AQI
            </div>
            <div className="font-display text-[64px] font-bold leading-none tabular-nums lg:text-[76px]">
              {formatAqi(best.effective_aqi)}
            </div>
            <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1 text-sm font-medium text-white/90">
              <span>
                Est. <b className="tabular-nums">{formatAqi(best.estimated_aqi)}</b>
              </span>
              <span className="inline-flex items-center gap-1.5">
                <ShieldCheck className="h-4 w-4" />
                <b className="tabular-nums">{formatConfidencePct(best.confidence_percentage)}</b> confidence
              </span>
              <span className="inline-flex items-center gap-1.5">
                <RadioTower className="h-4 w-4" />
                {formatAgeHours(freshest)} fresh
              </span>
            </div>
          </div>

          {/* Est vs Effective AQI bars */}
          <div className="hidden w-44 space-y-2.5 sm:block">
            {[
              { label: "Estimated", value: best.estimated_aqi },
              { label: "Effective", value: best.effective_aqi },
            ].map((m) => (
              <div key={m.label}>
                <div className="flex justify-between text-xs font-bold uppercase tracking-wide text-white/80">
                  <span>{m.label}</span>
                  <span className="tabular-nums">{formatAqi(m.value)}</span>
                </div>
                <div className="mt-1.5 h-2.5 overflow-hidden rounded-full bg-white/25">
                  <div
                    className="h-full rounded-full bg-white"
                    style={{ width: `${((m.value ?? 0) / maxAqi) * 100}%` }}
                  />
                </div>
              </div>
            ))}
            <div className="pt-1 text-xs font-semibold text-white/75">{sessionLabel}</div>
          </div>
        </div>

        {/* Captain's insight panel */}
        <div className="relative mt-6 rounded-2xl border border-white/50 bg-white/30 px-5 py-4 shadow-[inset_0_1px_0_rgb(255_255_255/0.5)] backdrop-blur-md">
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-[11px] font-bold uppercase tracking-[0.18em] text-navy-800">
              <span className="flex h-6 w-6 items-center justify-center rounded-lg bg-white/80 text-accent-dark shadow-sm">
                <ShieldCheck className="h-3.5 w-3.5" />
              </span>
              Captain&rsquo;s insight
            </div>
            {best.data_mode === "SIMULATED" && (
              <span className="rounded-full bg-fuchsia-100 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-fuchsia-800 ring-1 ring-fuchsia-300">
                Simulated data
              </span>
            )}
          </div>

          <p className="mt-2.5 text-[15px] font-semibold leading-relaxed text-navy-900">
            {insightSummary}
          </p>

          <dl className="mt-3.5 flex flex-wrap gap-x-7 gap-y-2">
            {insightStats.map((s) => (
              <div key={s.label} className="min-w-0">
                <dt className="text-[11px] font-bold uppercase tracking-wide text-navy-700/80">
                  {s.label}
                </dt>
                <dd className="mt-0.5 text-sm font-bold tabular-nums text-navy-950">
                  {s.value}
                </dd>
              </div>
            ))}
          </dl>

          {best.explanation && (
            <div className="mt-3.5 border-t border-white/60 pt-3">
              <button
                type="button"
                onClick={() => setWhyOpen((o) => !o)}
                aria-expanded={whyOpen}
                className="inline-flex items-center gap-1.5 text-[13px] font-bold text-navy-800 transition hover:text-navy-950"
              >
                <ChevronDown
                  className={`h-4 w-4 transition-transform ${whyOpen ? "rotate-180" : ""}`}
                />
                Why this recommendation?
              </button>
              {whyOpen && (
                <p className="mt-2 text-[13px] leading-relaxed text-navy-700">
                  {best.explanation}
                </p>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
