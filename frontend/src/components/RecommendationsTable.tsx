import { Fragment, useState } from "react";
import { ChevronDown, ChevronRight, RadioTower } from "lucide-react";
import type { Recommendation } from "../types/api";
import { getGroundDisplayName, getGroundMeta } from "../lib/groundMeta";
import {
  formatAqi,
  formatAgeHours,
  formatConfidencePct,
  formatDateTime,
  formatWindowRange,
} from "../lib/format";
import { DataModeBadge, EmptyState, VerdictPill } from "./ui";

const FLAG_LABELS: Record<string, string> = {
  STALE_DATA: "Stale data",
  HIGH_VARIANCE: "High variance",
  NO_VALID_DATA: "No valid data",
  SINGLE_STATION: "Single station",
};

const ROW_ACCENT: Record<Recommendation["verdict"], string> = {
  GO: "border-l-accent",
  CAUTION: "border-l-amber-400",
  HOLD: "border-l-coral",
  UNVERIFIED: "border-l-navy-300",
};

function AqiCell({ label, value }: { label: string; value: number | null }) {
  return (
    <div className="text-center">
      <div className="text-[11px] font-bold uppercase tracking-wide text-ink-muted">
        {label}
      </div>
      <div className="text-[15px] font-extrabold tabular-nums text-navy-900">
        {formatAqi(value)}
      </div>
    </div>
  );
}

export function DetailPanel({ rec }: { rec: Recommendation }) {
  const freshest = rec.contributing_stations.length
    ? Math.min(...rec.contributing_stations.map((s) => s.age_hours))
    : null;
  return (
    <div className="grid gap-5 bg-navy-50/50 px-6 py-5 text-[15px] md:grid-cols-2">
      <div>
        <h4 className="mb-1.5 text-[11px] font-bold uppercase tracking-[0.14em] text-ink-muted">
          Explanation
        </h4>
        <p className="leading-relaxed text-navy-800">
          {rec.explanation ?? "No explanation provided."}
        </p>
        {rec.flags.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {rec.flags.map((f) => (
              <span
                key={f}
                className="rounded-full bg-navy-100 px-2.5 py-1 text-[11px] font-semibold text-navy-700"
              >
                {FLAG_LABELS[f] ?? f}
              </span>
            ))}
          </div>
        )}
      </div>
      <div>
        <h4 className="mb-1.5 text-[11px] font-bold uppercase tracking-[0.14em] text-ink-muted">
          Contributing stations ({rec.contributing_stations.length})
        </h4>
        {rec.contributing_stations.length === 0 ? (
          <p className="text-ink-muted">No contributing stations.</p>
        ) : (
          <ul className="space-y-1.5">
            {rec.contributing_stations.map((s) => (
              <li
                key={s.station_id}
                className="flex items-center justify-between gap-2 rounded-lg bg-white px-3.5 py-2.5 text-[13px] ring-1 ring-navy-100"
              >
                <span className="inline-flex min-w-0 items-center gap-1.5 font-mono font-semibold text-navy-800">
                  <RadioTower className="h-3 w-3 shrink-0 text-navy-400" />
                  <span className="truncate">{s.station_id}</span>
                </span>
                <span className="shrink-0 text-ink-muted">
                  AQI {formatAqi(s.aqi)} · {s.distance_km.toFixed(1)} km ·{" "}
                  {formatAgeHours(s.age_hours)} old · w{" "}
                  {s.normalized_weight.toFixed(2)}
                </span>
              </li>
            ))}
          </ul>
        )}
        <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-1.5 text-[13px] text-ink-muted">
          <div>
            <dt className="inline font-semibold text-navy-700">Data mode: </dt>
            <dd className="inline"><DataModeBadge mode={rec.data_mode} /></dd>
          </div>
          <div>
            <dt className="inline font-semibold text-navy-700">Source: </dt>
            <dd className="inline">{rec.source_provider ?? "—"}</dd>
          </div>
          <div>
            <dt className="inline font-semibold text-navy-700">Freshest reading: </dt>
            <dd className="inline">{formatAgeHours(freshest)}</dd>
          </div>
          <div>
            <dt className="inline font-semibold text-navy-700">Generated: </dt>
            <dd className="inline">{formatDateTime(rec.generated_at)}</dd>
          </div>
          {rec.forecast_valid_from && rec.forecast_valid_until && (
            <div className="col-span-2">
              <dt className="inline font-semibold text-navy-700">Forecast window: </dt>
              <dd className="inline">
                {formatWindowRange(rec.forecast_valid_from, rec.forecast_valid_until)}
              </dd>
            </div>
          )}
        </dl>
      </div>
    </div>
  );
}

interface Props {
  recommendations: Recommendation[];
}

export default function RecommendationsTable({ recommendations }: Props) {
  const [expanded, setExpanded] = useState<Set<string>>(new Set());

  const toggle = (id: string) =>
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  if (recommendations.length === 0) {
    return (
      <EmptyState
        title="No recommendations for this selection"
        body="The backend has no scored records matching the chosen session, date and window. Window forecasts are only produced when the scoring job runs with window scoring enabled; current-observation records have no practice window. Adjust filters or check back after the next ingestion cycle."
      />
    );
  }

  return (
    <div className="overflow-x-auto -mx-6 px-6">
      <table className="w-full min-w-[900px] border-separate border-spacing-0 text-sm">
        <thead>
          <tr className="text-left text-[11px] font-bold uppercase tracking-[0.14em] text-ink-muted">
            <th className="w-10 px-3.5 py-3.5">#</th>
            <th className="px-3.5 py-3.5">Ground</th>
            <th className="px-3.5 py-3.5">Window</th>
            <th className="px-3.5 py-3.5">Verdict</th>
            <th className="px-3 py-3 text-center">Est. AQI</th>
            <th className="px-3 py-3 text-center">Eff. AQI</th>
            <th className="px-3 py-3 text-center">Confidence</th>
            <th className="px-3.5 py-3.5">Freshness</th>
            <th className="px-3.5 py-3.5">Flags</th>
            <th className="w-10 px-2 py-3" />
          </tr>
        </thead>
        <tbody>
          {recommendations.map((rec) => {
            const key = rec.recommendation_id ?? `${rec.ground_id}-${rec.rank}`;
            const isOpen = expanded.has(key);
            const freshest = rec.contributing_stations.length
              ? Math.min(...rec.contributing_stations.map((s) => s.age_hours))
              : null;
            const meta = getGroundMeta(rec.ground_id);
            return (
              <Fragment key={key}>
                <tr
                  onClick={() => toggle(key)}
                  className={`cursor-pointer border-l-4 bg-white transition hover:bg-navy-50/70 ${ROW_ACCENT[rec.verdict]}`}
                >
                  <td className="border-b border-navy-100/70 px-3.5 py-4 font-extrabold text-navy-300">
                    {rec.rank}
                  </td>
                  <td className="border-b border-navy-100/70 px-3.5 py-4">
                    <div className="font-bold text-[15px] text-navy-900">
                      {getGroundDisplayName(rec.ground_id)}
                    </div>
                    <div className="text-[13px] text-ink-muted">
                      {meta.city ? `${meta.city} · ` : ""}
                      {rec.ground_id}
                    </div>
                  </td>
                  <td className="border-b border-navy-100/70 px-3.5 py-4 text-[13px] text-ink-muted">
                    {rec.window_id ? (
                      <>
                        <div className="font-semibold text-navy-800">
                          {rec.window_id.replace(/_/g, " ")}
                        </div>
                        <div>{formatWindowRange(rec.window_start, rec.window_end)}</div>
                      </>
                    ) : (
                      <span>Current snapshot</span>
                    )}
                  </td>
                  <td className="border-b border-navy-100/70 px-3.5 py-4">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <VerdictPill verdict={rec.verdict} />
                      <DataModeBadge mode={rec.data_mode} />
                    </div>
                  </td>
                  <td className="border-b border-navy-100/70 px-3.5 py-4">
                    <AqiCell label="Est." value={rec.estimated_aqi} />
                  </td>
                  <td className="border-b border-navy-100/70 px-3.5 py-4">
                    <AqiCell label="Eff." value={rec.effective_aqi} />
                  </td>
                  <td className="border-b border-navy-100/70 px-3.5 py-4 text-center">
                    <div className="text-[15px] font-extrabold tabular-nums text-navy-900">
                      {formatConfidencePct(rec.confidence_percentage)}
                    </div>
                    <div className="text-[11px] font-bold uppercase text-ink-muted">
                      {rec.confidence}
                    </div>
                  </td>
                  <td className="border-b border-navy-100/70 px-3.5 py-4 text-[13px] text-ink-muted">
                    {formatAgeHours(freshest)}
                    <div className="text-[10px]">
                      {rec.contributing_stations.length} station
                      {rec.contributing_stations.length === 1 ? "" : "s"}
                    </div>
                  </td>
                  <td className="border-b border-navy-100/70 px-3.5 py-4">
                    <div className="flex max-w-44 flex-wrap gap-1">
                      {rec.flags.length === 0 ? (
                        <span className="text-[13px] text-navy-200">—</span>
                      ) : (
                        rec.flags.map((f) => (
                          <span
                            key={f}
                            className="rounded bg-navy-100 px-1.5 py-0.5 text-[11px] font-bold uppercase tracking-wide text-navy-600"
                          >
                            {FLAG_LABELS[f] ?? f}
                          </span>
                        ))
                      )}
                    </div>
                  </td>
                  <td className="border-b border-navy-100/70 px-2 py-3.5 text-navy-300">
                    {isOpen ? (
                      <ChevronDown className="h-4 w-4" />
                    ) : (
                      <ChevronRight className="h-4 w-4" />
                    )}
                  </td>
                </tr>
                {isOpen && (
                  <tr>
                    <td colSpan={10} className="border-b border-navy-100/70 p-0">
                      <DetailPanel rec={rec} />
                    </td>
                  </tr>
                )}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
