import { RadioTower, Clock3, MoveRight, Scale } from "lucide-react";
import type { Recommendation } from "../types/api";
import { getGroundDisplayName } from "../lib/groundMeta";
import { formatAqi, formatAgeHours } from "../lib/format";
import { SectionCard, EmptyState } from "./ui";

const MAX_RECS = 3;

function reliabilityNote(ageHours: number, distanceKm: number): string {
  const fresh = ageHours <= 1;
  const near = distanceKm <= 1;
  if (fresh && near) return "Nearest & freshest — strongest evidence";
  if (fresh) return "Fresh but distant";
  if (near) return "Close but ageing";
  return "Distant and ageing — weak evidence";
}

export default function StationEvidence({
  recommendations,
  bare = false,
}: {
  recommendations: Recommendation[];
  /** When true, render content only (for use inside tabs). */
  bare?: boolean;
}) {
  // Use the top-ranked records that actually have station evidence.
  const withStations = recommendations
    .filter((r) => r.contributing_stations.length > 0)
    .slice(0, MAX_RECS);

  if (withStations.length === 0) {
    const empty = (
      <EmptyState
        title="No station evidence for this selection"
        body="None of the returned recommendations have contributing station records. This happens for UNVERIFIED results or when the backend has no station snapshots for the selected session/date."
      />
    );
    if (bare) return empty;
    return (
      <SectionCard
        id="stations"
        title="Station Evidence"
        subtitle="The monitoring stations behind each estimate — distance, freshness and contribution weight."
      >
        {empty}
      </SectionCard>
    );
  }

  const inner = (
      <>
        <p className="mb-4 text-[13px] leading-relaxed text-ink-muted">
          Why one ground's estimate is more trustworthy than another's: nearby,
          fresh stations carry more weight.
        </p>
        <div className="grid gap-5 lg:grid-cols-3">
        {withStations.map((rec) => (
          <div
            key={rec.recommendation_id ?? `${rec.ground_id}-${rec.rank}`}
            className="rounded-xl border border-navy-100 bg-navy-50/40 p-5"
          >
            <div className="flex items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="truncate text-[15px] font-bold text-navy-900">
                  {getGroundDisplayName(rec.ground_id)}
                </div>
                <div className="text-[13px] text-ink-muted">
                  #{rec.rank} · {rec.window_id?.replace(/_/g, " ") ?? "current"}
                </div>
              </div>
              <span className="rounded-md bg-white px-2 py-1 text-xs font-bold tabular-nums text-navy-800 ring-1 ring-navy-100">
                {formatAqi(rec.effective_aqi)}
              </span>
            </div>

            <ul className="mt-3 space-y-2.5">
              {rec.contributing_stations.map((s) => (
                <li key={s.station_id} className="rounded-lg bg-white p-3 ring-1 ring-navy-100">
                  <div className="flex items-center justify-between gap-2">
                    <span className="inline-flex min-w-0 items-center gap-1.5 font-mono text-[13px] font-semibold text-navy-800">
                      <RadioTower className="h-3.5 w-3.5 shrink-0 text-navy-400" />
                      <span className="truncate">{s.station_id}</span>
                    </span>
                    <span className="shrink-0 text-[13px] font-bold tabular-nums text-navy-900">
                      AQI {formatAqi(s.aqi)}
                    </span>
                  </div>

                  {/* Contribution weight bar */}
                  <div className="mt-2">
                    <div className="flex items-center justify-between text-[11px] text-ink-muted">
                      <span className="inline-flex items-center gap-1">
                        <MoveRight className="h-3 w-3" /> weight
                      </span>
                      <span className="font-semibold text-navy-700">
                        {Math.round(s.normalized_weight * 100)}%
                      </span>
                    </div>
                    <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-navy-100">
                      <div
                        className="h-full rounded-full bg-gradient-to-r from-accent to-accent-dark"
                        style={{ width: `${Math.max(4, s.normalized_weight * 100)}%` }}
                      />
                    </div>
                  </div>

                  <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-ink-muted">
                    <span className="inline-flex items-center gap-1">
                      <Scale className="h-3 w-3" />
                      {s.distance_km.toFixed(2)} km
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <Clock3 className="h-3 w-3" />
                      {formatAgeHours(s.age_hours)} old
                    </span>
                  </div>

                  <p
                    className={`mt-1.5 text-[11px] font-semibold uppercase tracking-wide ${
                      s.age_hours <= 1 && s.distance_km <= 1
                        ? "text-accent-dark"
                        : "text-ink-muted"
                    }`}
                  >
                    {reliabilityNote(s.age_hours, s.distance_km)}
                  </p>
                </li>
              ))}
            </ul>
          </div>
        ))}
        </div>
      </>
  );

  if (bare) return inner;
  return (
    <SectionCard
      id="stations"
      title="Station Evidence"
      subtitle="Why one ground's estimate is more trustworthy than another's: nearby, fresh stations carry more weight."
    >
      {inner}
    </SectionCard>
  );
}
