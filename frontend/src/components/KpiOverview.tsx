import { MapPin, CircleCheck, Gauge, ShieldCheck } from "lucide-react";
import type { Recommendation } from "../types/api";
import { formatAqi, formatConfidencePct } from "../lib/format";
import { Card } from "./ui";

interface Props {
  recommendations: Recommendation[];
}

const isEligible = (r: Recommendation) =>
  r.verdict === "GO" || r.verdict === "CAUTION";

export default function KpiOverview({ recommendations }: Props) {
  const grounds = new Set(recommendations.map((r) => r.ground_id)).size;
  const eligible = recommendations.filter(isEligible);
  const bestAqi =
    eligible.length > 0
      ? Math.min(...eligible.map((r) => r.effective_aqi ?? Infinity))
      : null;
  const topConfidence =
    recommendations.length > 0
      ? Math.max(...recommendations.map((r) => r.confidence_percentage))
      : null;

  const cards = [
    {
      label: "Grounds compared",
      value: String(grounds),
      sub: "distinct venues scored",
      icon: <MapPin className="h-5 w-5" />,
      tint: "bg-navy-800 text-navy-200",
    },
    {
      label: "Eligible recommendations",
      value: String(eligible.length),
      sub: "GO or CAUTION verdicts",
      icon: <CircleCheck className="h-5 w-5" />,
      tint: "bg-accent-soft text-accent-dark",
    },
    {
      label: "Best Effective AQI",
      value: bestAqi !== null && Number.isFinite(bestAqi) ? formatAqi(bestAqi) : "—",
      sub: "lowest eligible score",
      icon: <Gauge className="h-5 w-5" />,
      tint: "bg-grape-soft text-grape",
    },
    {
      label: "Highest confidence",
      value: topConfidence !== null ? formatConfidencePct(topConfidence) : "—",
      sub: "heuristic, not calibrated",
      icon: <ShieldCheck className="h-5 w-5" />,
      tint: "bg-coral-soft text-coral",
    },
  ];

  return (
    <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
      {cards.map((c) => (
        <Card key={c.label} className="flex items-center gap-4 px-5 py-4">
          <div className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl ${c.tint}`}>
            {c.icon}
          </div>
          <div className="min-w-0">
            <div className="text-[11px] font-semibold uppercase tracking-wide text-ink-muted">
              {c.label}
            </div>
            <div className="text-2xl font-extrabold tabular-nums text-navy-900">
              {c.value}
            </div>
            <div className="truncate text-[11px] text-ink-muted">{c.sub}</div>
          </div>
        </Card>
      ))}
    </div>
  );
}
