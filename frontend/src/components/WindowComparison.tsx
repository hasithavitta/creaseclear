import { FlaskConical, Crown } from "lucide-react";
import type { Recommendation, WindowId } from "../types/api";
import { getGroundDisplayName } from "../lib/groundMeta";
import { formatAqi, formatConfidencePct, formatWindowRange } from "../lib/format";
import {
  getWindowStatus,
  WINDOW_STATUS_LABELS,
  type WindowStatus,
} from "../lib/windows";
import { DataModeBadge, VerdictPill } from "./ui";

const WINDOWS: { id: WindowId; label: string; hint: string }[] = [
  { id: "EARLY_MORNING", label: "Early Morning", hint: "06:00–08:00 local" },
  { id: "MORNING", label: "Morning", hint: "08:00–10:00 local" },
  { id: "EVENING", label: "Evening", hint: "16:00–18:00 local" },
];

const STATUS_STYLES: Record<WindowStatus, string> = {
  elapsed: "bg-navy-100 text-ink-muted",
  live: "bg-sky-100 text-sky-800",
  upcoming: "bg-accent-soft text-accent-dark",
};

interface Props {
  recommendations: Recommendation[];
  practiceDate: string;
}

/**
 * Compares the three candidate practice windows using only records that
 * carry window metadata. Current-observation records (window_id = null) are
 * never substituted for forecasts. Elapsed windows are marked and muted —
 * historical dates keep their full comparison but are never presented as
 * upcoming recommendations. The best upcoming eligible window is crowned.
 */
export default function WindowComparison({ recommendations, practiceDate }: Props) {
  const windowed = recommendations.filter((r) => r.window_id !== null);
  const currentOnly = recommendations.length > 0 && windowed.length === 0;
  const statuses = new Map<WindowId, WindowStatus>();
  for (const w of WINDOWS) {
    const rows = windowed.filter((r) => r.window_id === w.id);
    statuses.set(
      w.id,
      rows.length > 0
        ? getWindowStatus(w.id, rows[0].practice_date, rows[0].timezone)
        : getWindowStatus(w.id, practiceDate, null),
    );
  }
  const allElapsed = windowed.length > 0 && [...statuses.values()].every((s) => s === "elapsed");

  // Crown the best eligible record among non-elapsed windows.
  const bestUpcomingId = (() => {
    const candidates = windowed.filter(
      (r) =>
        r.window_id !== null &&
        statuses.get(r.window_id) !== "elapsed" &&
        (r.verdict === "GO" || r.verdict === "CAUTION"),
    );
    candidates.sort((a, b) => (a.effective_aqi ?? Infinity) - (b.effective_aqi ?? Infinity));
    return candidates[0]?.recommendation_id ?? null;
  })();

  return (
    <div>
      {allElapsed && (
        <p className="mb-4 rounded-xl bg-navy-100 px-5 py-3 text-[13px] font-medium text-navy-700 ring-1 ring-navy-200">
          Historical view — every window below has already elapsed for{" "}
          {practiceDate}. Shown for comparison only; none are upcoming
          recommendations.
        </p>
      )}
      <div className="grid gap-4 md:grid-cols-3">
        {WINDOWS.map(({ id, label, hint }) => {
          const rows = windowed
            .filter((r) => r.window_id === id)
            .sort(
              (a, b) =>
                (a.effective_aqi ?? Infinity) - (b.effective_aqi ?? Infinity),
            );
          const status = statuses.get(id) ?? "upcoming";
          const best =
            rows.find((r) => r.verdict === "GO" || r.verdict === "CAUTION") ?? null;
          const unavailable = rows.length === 0;
          const elapsed = status === "elapsed";
          const isTopPick = best !== null && best.recommendation_id === bestUpcomingId;

          return (
            <div
              key={id}
              className={`relative flex flex-col rounded-2xl border p-6 transition ${
                unavailable
                  ? "border-dashed border-navy-200 bg-navy-50/40"
                  : isTopPick
                    ? "border-accent/50 bg-gradient-to-b from-accent-soft/70 to-white shadow-[0_8px_24px_-12px_rgb(24_184_154/0.4)]"
                    : elapsed
                      ? "border-navy-100 bg-navy-50/50 opacity-80"
                      : "border-navy-100 bg-white hover:border-navy-200 hover:shadow-md"
              }`}
            >
              {isTopPick && (
                <span className="absolute -top-2.5 right-4 inline-flex items-center gap-1 rounded-full bg-navy-900 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-accent">
                  <Crown className="h-3 w-3" /> Top pick
                </span>
              )}
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h4 className="font-display text-lg font-semibold text-navy-900">{label}</h4>
                  <p className="text-[13px] text-ink-muted">
                    {hint} · {practiceDate}
                  </p>
                </div>
                <div className="flex flex-col items-end gap-1">
                  {!unavailable && (
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide ${STATUS_STYLES[status]}`}
                    >
                      {WINDOW_STATUS_LABELS[status]}
                    </span>
                  )}
                  {best?.data_mode === "SIMULATED" && (
                    <span className="inline-flex items-center gap-1 rounded bg-fuchsia-100 px-1.5 py-0.5 text-[10px] font-bold uppercase text-fuchsia-800">
                      <FlaskConical className="h-3 w-3" /> Sim
                    </span>
                  )}
                </div>
              </div>

              {unavailable ? (
                <p className="mt-3 flex-1 text-[13px] leading-relaxed text-ink-muted">
                  {currentOnly
                    ? "No forecast-window records exist for this date. Only current-observation scores are available — current readings are not treated as future forecasts."
                    : "No scored recommendations for this window on the selected date."}
                </p>
              ) : best ? (
                <div className="mt-4 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-[15px] font-bold text-navy-900">
                      {getGroundDisplayName(best.ground_id)}
                    </span>
                    <VerdictPill verdict={best.verdict} />
                  </div>
                  <div className="mt-3 grid grid-cols-3 gap-2 text-center">
                    <div className="rounded-xl bg-white/80 py-2 ring-1 ring-navy-100">
                      <div className="text-[11px] font-bold uppercase text-ink-muted">Est.</div>
                      <div className="text-lg font-extrabold tabular-nums text-navy-900">{formatAqi(best.estimated_aqi)}</div>
                    </div>
                    <div className="rounded-xl bg-white/80 py-2 ring-1 ring-navy-100">
                      <div className="text-[11px] font-bold uppercase text-ink-muted">Eff.</div>
                      <div className="text-lg font-extrabold tabular-nums text-navy-900">{formatAqi(best.effective_aqi)}</div>
                    </div>
                    <div className="rounded-xl bg-white/80 py-2 ring-1 ring-navy-100">
                      <div className="text-[11px] font-bold uppercase text-ink-muted">Conf.</div>
                      <div className="text-lg font-extrabold tabular-nums text-navy-900">{formatConfidencePct(best.confidence_percentage)}</div>
                    </div>
                  </div>
                  <p className="mt-2.5 text-[13px] leading-snug text-ink-muted">
                    {rows.length} ground{rows.length === 1 ? "" : "s"} scored ·{" "}
                    {formatWindowRange(best.window_start, best.window_end)}
                    {best.timezone ? ` ${best.timezone}` : ""}
                    {elapsed ? " · past window" : ""}
                  </p>
                  <div className="mt-2">
                    <DataModeBadge mode={best.data_mode} />
                  </div>
                </div>
              ) : (
                <div className="mt-4 flex-1">
                  <p className="text-[13px] font-bold text-coral">
                    Scored, but no eligible window — all grounds HOLD/UNVERIFIED.
                  </p>
                  <ul className="mt-2 space-y-1.5">
                    {rows.map((r) => (
                      <li key={r.recommendation_id ?? r.ground_id} className="flex items-center justify-between text-[13px] text-ink-muted">
                        <span className="truncate">{getGroundDisplayName(r.ground_id)}</span>
                        <VerdictPill verdict={r.verdict} />
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
