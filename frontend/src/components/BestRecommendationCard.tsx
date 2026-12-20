import { Trophy, MapPin, Clock3, Gauge, ShieldCheck } from "lucide-react";
import type { Recommendation } from "../types/api";
import { getGroundDisplayName, getGroundMeta } from "../lib/groundMeta";
import { formatAqi, formatConfidencePct, formatWindowRange } from "../lib/format";
import { DataModeBadge, VerdictPill } from "./ui";

const HERO_STYLES: Record<Recommendation["verdict"], string> = {
  GO: "from-accent/15 via-white to-white border-accent/40",
  CAUTION: "from-amber-100/70 via-white to-white border-amber-300/60",
  HOLD: "from-coral/10 via-white to-white border-coral/40",
  UNVERIFIED: "from-navy-100/60 via-white to-white border-navy-200",
};

interface Props {
  best: Recommendation;
  sessionLabel: string;
}

export default function BestRecommendationCard({ best, sessionLabel }: Props) {
  const meta = getGroundMeta(best.ground_id);
  const windowLabel =
    best.window_id?.replace(/_/g, " ").toLowerCase() ?? "current conditions";

  return (
    <div
      className={`rounded-2xl border bg-gradient-to-br p-6 shadow-[0_1px_3px_rgb(23_32_51/0.06),0_12px_32px_-16px_rgb(23_32_51/0.18)] ${HERO_STYLES[best.verdict]}`}
    >
      <div className="flex flex-wrap items-start justify-between gap-6">
        <div className="flex items-start gap-4">
          <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl bg-navy-900 text-accent shadow-lg">
            <Trophy className="h-7 w-7" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <h3 className="text-2xl font-extrabold tracking-tight text-navy-900">
                {getGroundDisplayName(best.ground_id)}
              </h3>
              <VerdictPill verdict={best.verdict} large />
              <DataModeBadge mode={best.data_mode} />
            </div>
            <p className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-ink-muted">
              <span className="inline-flex items-center gap-1">
                <MapPin className="h-3.5 w-3.5" />
                {meta.city || "Location n/a"} · {best.ground_id}
              </span>
              <span className="inline-flex items-center gap-1 capitalize">
                <Clock3 className="h-3.5 w-3.5" />
                {windowLabel}
                {best.window_start && best.window_end && (
                  <> · {formatWindowRange(best.window_start, best.window_end)}</>
                )}
              </span>
              {best.practice_date && <span>· {best.practice_date}</span>}
              <span className="text-navy-400">· {sessionLabel}</span>
            </p>
          </div>
        </div>

        <div className="flex items-center gap-6">
          <div className="text-right">
            <div className="text-[11px] font-bold uppercase tracking-wider text-ink-muted">
              Effective AQI
            </div>
            <div className="text-5xl font-black tabular-nums leading-none text-navy-900">
              {formatAqi(best.effective_aqi)}
            </div>
          </div>
          <div className="h-12 w-px bg-navy-200" />
          <div className="space-y-1.5 text-right">
            <div className="flex items-center justify-end gap-1.5 text-xs text-ink-muted">
              <Gauge className="h-3.5 w-3.5" />
              Est. <span className="font-bold tabular-nums text-navy-800">{formatAqi(best.estimated_aqi)}</span>
            </div>
            <div className="flex items-center justify-end gap-1.5 text-xs text-ink-muted">
              <ShieldCheck className="h-3.5 w-3.5" />
              <span className="font-bold tabular-nums text-navy-800">
                {formatConfidencePct(best.confidence_percentage)}
              </span>{" "}
              confidence
            </div>
            {best.confidence_penalty !== null && best.confidence_penalty > 0 && (
              <div className="text-[11px] text-ink-muted">
                +{best.confidence_penalty} penalty applied
              </div>
            )}
          </div>
        </div>
      </div>

      {best.explanation && (
        <p className="mt-5 rounded-xl bg-white/80 px-4 py-3 text-sm leading-relaxed text-navy-800 ring-1 ring-navy-100">
          {best.explanation}
        </p>
      )}
    </div>
  );
}
