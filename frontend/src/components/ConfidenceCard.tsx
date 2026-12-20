import { ShieldCheck, RadioTower } from "lucide-react";
import type { Recommendation } from "../types/api";
import { getGroundDisplayName } from "../lib/groundMeta";
import { formatConfidencePct, formatAgeHours } from "../lib/format";
import { Card } from "./ui";

const CONFIDENCE_COLOR: Record<Recommendation["confidence"], string> = {
  HIGH: "#18b89a",
  MEDIUM: "#f4a988",
  LOW: "#f07878",
};

interface Props {
  best: Recommendation | null;
  fallbackConfidence: number | null;
}

/** Circular confidence indicator + station evidence breakdown. */
export default function ConfidenceCard({ best, fallbackConfidence }: Props) {
  const pct = best?.confidence_percentage ?? fallbackConfidence ?? 0;
  const level = best?.confidence ?? "LOW";
  const color = CONFIDENCE_COLOR[level];
  const stations = best?.contributing_stations ?? [];
  const maxWeight = Math.max(...stations.map((s) => s.normalized_weight), 0.0001);
  const freshest = stations.length
    ? Math.min(...stations.map((s) => s.age_hours))
    : null;

  const radius = 34;
  const circumference = 2 * Math.PI * radius;
  const dash = (Math.min(pct, 100) / 100) * circumference;

  return (
    <Card className="flex h-full flex-col p-6">
      <div className="text-xs font-bold uppercase tracking-[0.16em] text-ink-muted">
        Air quality confidence
      </div>

      <div className="mt-3 flex items-center gap-5">
        {/* Donut */}
        <div className="relative h-28 w-28 shrink-0">
          <svg viewBox="0 0 84 84" className="h-full w-full -rotate-90">
            <circle cx="42" cy="42" r={radius} fill="none" stroke="#eef0f4" strokeWidth="9" />
            <circle
              cx="42"
              cy="42"
              r={radius}
              fill="none"
              stroke={color}
              strokeWidth="9"
              strokeLinecap="round"
              strokeDasharray={`${dash} ${circumference - dash}`}
              className="transition-all duration-700"
            />
          </svg>
          <div className="absolute inset-0 flex flex-col items-center justify-center">
            <span className="text-3xl font-bold tabular-nums text-navy-900">
              {formatConfidencePct(pct)}
            </span>
            <span className="text-[10px] font-bold uppercase tracking-wide text-ink-muted">
              {level}
            </span>
          </div>
        </div>

        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5 text-base font-bold text-navy-900">
            <ShieldCheck className="h-4 w-4" style={{ color }} />
            {level} confidence
          </div>
          <p className="mt-1 text-[13px] leading-snug text-ink-muted">
            {best
              ? `Evidence behind ${getGroundDisplayName(best.ground_id)}`
              : "No eligible recommendation selected"}
          </p>
          <div className="mt-2 flex items-center gap-3 text-[13px] font-semibold text-navy-700">
            <span className="inline-flex items-center gap-1">
              <RadioTower className="h-3.5 w-3.5" />
              {stations.length} station{stations.length === 1 ? "" : "s"}
            </span>
            <span>freshest {formatAgeHours(freshest)}</span>
          </div>
        </div>
      </div>

      {/* Station reliability breakdown */}
      <div className="mt-4 flex-1 space-y-2">
        {stations.length === 0 ? (
          <p className="rounded-xl bg-navy-50 px-3 py-2.5 text-[13px] text-ink-muted">
            No contributing station data for this pick.
          </p>
        ) : (
          stations.map((s) => (
            <div key={s.station_id}>
              <div className="flex items-center justify-between text-[13px]">
                <span className="truncate font-mono font-semibold text-navy-800">
                  {s.station_id}
                </span>
                <span className="font-bold tabular-nums text-navy-700">
                  {Math.round(s.normalized_weight * 100)}%
                </span>
              </div>
              <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-navy-100">
                <div
                  className="h-full rounded-full"
                  style={{
                    width: `${Math.max(4, (s.normalized_weight / maxWeight) * 100)}%`,
                    backgroundColor: color,
                  }}
                />
              </div>
            </div>
          ))
        )}
      </div>

      <p className="mt-3 text-xs leading-snug text-ink-muted">
        Deterministic heuristic — freshness, station count and nearby agreement.
        Not a calibrated probability.
      </p>
    </Card>
  );
}
