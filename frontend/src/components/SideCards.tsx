import { MapPin, RadioTower, Database, Clock3, CalendarClock } from "lucide-react";
import type { Recommendation, WindowId } from "../types/api";
import { getGroundDisplayName } from "../lib/groundMeta";
import { formatAqi, formatAgeHours, formatDateTime } from "../lib/format";
import { getWindowStatus, WINDOW_STATUS_LABELS } from "../lib/windows";
import { Card, VerdictPill } from "./ui";

const WINDOWS: { id: WindowId; label: string }[] = [
  { id: "EARLY_MORNING", label: "Early" },
  { id: "MORNING", label: "Morning" },
  { id: "EVENING", label: "Evening" },
];

interface Props {
  recommendations: Recommendation[];
  practiceDate: string;
}

/** Compact card: ground/station coverage for the loaded session. */
export function CoverageCard({ recommendations }: { recommendations: Recommendation[] }) {
  const grounds = [...new Set(recommendations.map((r) => r.ground_id))];
  const stationIds = new Set(
    recommendations.flatMap((r) => r.contributing_stations.map((s) => s.station_id)),
  );
  const modes = new Set(recommendations.map((r) => r.data_mode).filter(Boolean));

  return (
    <Card className="p-6">
      <div className="flex items-center justify-between">
        <div className="text-xs font-bold uppercase tracking-[0.16em] text-ink-muted">
          Ground coverage
        </div>
        <MapPin className="h-4 w-4 text-ink-muted" />
      </div>
      <div className="mt-3 space-y-1.5">
        {grounds.length === 0 && (
          <p className="text-[13px] text-ink-muted">No grounds scored for this selection.</p>
        )}
        {grounds.slice(0, 4).map((gid) => (
          <div key={gid} className="flex items-baseline justify-between gap-2 text-[15px]">
            <span className="min-w-0 flex-1 font-semibold leading-snug text-navy-900">
              {getGroundDisplayName(gid)}
            </span>
            <span className="shrink-0 text-[13px] text-ink-muted">{gid}</span>
          </div>
        ))}
        {grounds.length > 4 && (
          <p className="text-[13px] text-ink-muted">+{grounds.length - 4} more</p>
        )}
      </div>
      <div className="mt-4 flex items-center gap-4 border-t border-navy-100 pt-3.5 text-[13px] font-semibold text-ink-muted">
        <span className="inline-flex items-center gap-1">
          <RadioTower className="h-3.5 w-3.5" />
          {stationIds.size} stations
        </span>
        <span className="inline-flex items-center gap-1">
          <Database className="h-3.5 w-3.5" />
          {[...modes].map((m) => m).join(", ") || "—"}
        </span>
      </div>
    </Card>
  );
}

/** Bar chart comparing the three practice windows (actual scored values). */
export function WindowAnalysisCard({ recommendations, practiceDate }: Props) {
  const maxAqi = Math.max(
    ...WINDOWS.map(({ id }) => {
      const best = recommendations
        .filter((r) => r.window_id === id && (r.verdict === "GO" || r.verdict === "CAUTION"))
        .sort((a, b) => (a.effective_aqi ?? Infinity) - (b.effective_aqi ?? Infinity))[0];
      return best?.effective_aqi ?? 0;
    }),
    1,
  );

  return (
    <Card className="p-6">
      <div className="flex items-center justify-between">
        <div className="text-xs font-bold uppercase tracking-[0.16em] text-ink-muted">
          Practice window analysis
        </div>
        <CalendarClock className="h-4 w-4 text-ink-muted" />
      </div>
      <div className="mt-4 space-y-3.5">
        {WINDOWS.map(({ id, label }) => {
          const rows = recommendations
            .filter((r) => r.window_id === id)
            .sort((a, b) => (a.effective_aqi ?? Infinity) - (b.effective_aqi ?? Infinity));
          const best = rows.find((r) => r.verdict === "GO" || r.verdict === "CAUTION") ?? null;
          const status =
            rows.length > 0
              ? getWindowStatus(id, rows[0].practice_date, rows[0].timezone)
              : getWindowStatus(id, practiceDate, null);
          const value = best?.effective_aqi ?? null;
          const width = value !== null ? Math.max(6, (value / maxAqi) * 100) : 0;
          const barColor =
            status === "elapsed"
              ? "bg-navy-300"
              : best?.verdict === "GO"
                ? "bg-accent"
                : best?.verdict === "CAUTION"
                  ? "bg-peach"
                  : "bg-navy-300";

          return (
            <div key={id}>
              <div className="flex items-center justify-between text-[13px]">
                <span className="font-semibold text-navy-800">
                  {label}
                  <span className="ml-1.5 text-[13px] font-bold uppercase text-ink-muted">
                    {WINDOW_STATUS_LABELS[status]}
                  </span>
                </span>
                <span className="font-extrabold tabular-nums text-navy-900">
                  {value !== null ? formatAqi(value) : "—"}
                </span>
              </div>
              <div className="mt-1.5 h-2.5 overflow-hidden rounded-full bg-navy-100">
                <div
                  className={`h-full rounded-full transition-all duration-500 ${barColor} ${status === "elapsed" ? "opacity-50" : ""}`}
                  style={{ width: `${width}%` }}
                />
              </div>
              {best && (
                <div className="mt-1 flex items-center justify-between text-[13px] text-ink-muted">
                  <span className="truncate">{getGroundDisplayName(best.ground_id)}</span>
                  <VerdictPill verdict={best.verdict} />
                </div>
              )}
            </div>
          );
        })}
      </div>
      <p className="mt-4 text-xs leading-snug text-ink-muted">
        Best eligible Effective AQI per window · lower is better · elapsed windows muted.
      </p>
    </Card>
  );
}

/** Compact data-freshness / run summary card. */
export function FreshnessCard({ recommendations }: { recommendations: Recommendation[] }) {
  const freshest = recommendations.length
    ? Math.min(
        ...recommendations.map((r) =>
          r.contributing_stations.length
            ? Math.min(...r.contributing_stations.map((s) => s.age_hours))
            : Infinity,
        ),
      )
    : null;
  const oldest = recommendations.length
    ? Math.max(
        ...recommendations.map((r) =>
          r.contributing_stations.length
            ? Math.max(...r.contributing_stations.map((s) => s.age_hours))
            : 0,
        ),
      )
    : null;
  const generated = recommendations[0]?.generated_at ?? null;

  const rows = [
    { icon: <Clock3 className="h-3.5 w-3.5" />, label: "Freshest reading", value: formatAgeHours(
        freshest !== null && Number.isFinite(freshest) ? freshest : null,
      ) },
    { icon: <Clock3 className="h-3.5 w-3.5" />, label: "Oldest reading", value: formatAgeHours(oldest) },
    { icon: <Database className="h-3.5 w-3.5" />, label: "Scored records", value: String(recommendations.length) },
    { icon: <CalendarClock className="h-3.5 w-3.5" />, label: "Generated", value: generated ? formatDateTime(generated) : "—" },
  ];

  return (
    <Card className="p-6">
      <div className="flex items-center justify-between">
        <div className="text-xs font-bold uppercase tracking-[0.16em] text-ink-muted">
          Data freshness
        </div>
        <Clock3 className="h-4 w-4 text-ink-muted" />
      </div>
      <dl className="mt-3 space-y-2">
        {rows.map((r) => (
          <div key={r.label} className="flex items-center justify-between gap-2 text-[13px]">
            <dt className="inline-flex items-center gap-1.5 text-ink-muted">
              {r.icon}
              {r.label}
            </dt>
            <dd className="font-bold tabular-nums text-navy-900">{r.value}</dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}
