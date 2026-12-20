import { Fragment, useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import type { Recommendation } from "../types/api";
import { getGroundDisplayName, getGroundMeta } from "../lib/groundMeta";
import {
  formatAqi,
  formatAgeHours,
  formatConfidencePct,
  formatWindowRange,
} from "../lib/format";
import { DataModeBadge, EmptyState, VerdictPill } from "./ui";
import { DetailPanel } from "./RecommendationsTable";

const FLAG_LABELS: Record<string, string> = {
  STALE_DATA: "Stale",
  HIGH_VARIANCE: "Variance",
  NO_VALID_DATA: "No data",
  SINGLE_STATION: "1 station",
};

const ROW_ACCENT: Record<Recommendation["verdict"], string> = {
  GO: "border-l-accent",
  CAUTION: "border-l-amber-400",
  HOLD: "border-l-coral",
  UNVERIFIED: "border-l-navy-300",
};

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="text-center">
      <div className="text-[11px] font-bold uppercase tracking-wide text-ink-muted">
        {label}
      </div>
      <div className="text-[15px] font-extrabold tabular-nums text-navy-900">
        {value}
      </div>
    </div>
  );
}

interface Props {
  recommendations: Recommendation[];
}

/** Compact post-activity-style comparison rows with expandable provenance. */
export default function ComparisonList({ recommendations }: Props) {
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
        body="The backend has no scored records matching the chosen session, date, window or search. Adjust filters or check back after the next ingestion cycle."
      />
    );
  }

  return (
    <ul className="divide-y divide-navy-100/80">
      {recommendations.map((rec) => {
        const key = rec.recommendation_id ?? `${rec.ground_id}-${rec.rank}`;
        const isOpen = expanded.has(key);
        const meta = getGroundMeta(rec.ground_id);
        const freshest = rec.contributing_stations.length
          ? Math.min(...rec.contributing_stations.map((s) => s.age_hours))
          : null;

        return (
          <Fragment key={key}>
            <li>
              <button
                onClick={() => toggle(key)}
                aria-expanded={isOpen}
                className={`flex w-full items-center gap-4 border-l-4 px-5 py-3.5 text-left transition hover:bg-navy-50/60 ${ROW_ACCENT[rec.verdict]}`}
              >
                <span className="w-7 shrink-0 text-base font-black text-navy-300">
                  {rec.rank}
                </span>

                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="truncate text-[17px] font-bold text-navy-900">
                      {getGroundDisplayName(rec.ground_id)}
                    </span>
                    <VerdictPill verdict={rec.verdict} />
                    <DataModeBadge mode={rec.data_mode} />
                  </span>
                  <span className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[13px] text-ink-muted">
                    <span>{meta.city || rec.ground_id}</span>
                    <span>·</span>
                    <span className="capitalize">
                      {rec.window_id?.replace(/_/g, " ").toLowerCase() ?? "current snapshot"}
                    </span>
                    {rec.window_start && rec.window_end && (
                      <>
                        <span>·</span>
                        <span>{formatWindowRange(rec.window_start, rec.window_end)}</span>
                      </>
                    )}
                  </span>
                  {rec.flags.length > 0 && (
                    <span className="mt-1 flex flex-wrap gap-1">
                      {rec.flags.map((f) => (
                        <span
                          key={f}
                          className="rounded bg-navy-100 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-navy-600"
                        >
                          {FLAG_LABELS[f] ?? f}
                        </span>
                      ))}
                    </span>
                  )}
                </span>

                <span className="hidden shrink-0 items-center gap-6 sm:flex">
                  <Stat label="Est." value={formatAqi(rec.estimated_aqi)} />
                  <Stat label="Eff." value={formatAqi(rec.effective_aqi)} />
                  <Stat label="Conf." value={formatConfidencePct(rec.confidence_percentage)} />
                  <Stat label="Fresh" value={formatAgeHours(freshest)} />
                </span>

                <span className="shrink-0 text-navy-300">
                  {isOpen ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                </span>
              </button>
            </li>
            {isOpen && (
              <li className="border-l-4 border-l-transparent bg-navy-50/50 px-4 py-4">
                <DetailPanel rec={rec} />
              </li>
            )}
          </Fragment>
        );
      })}
    </ul>
  );
}
