import { Scale, RadioTower } from "lucide-react";
import type { Recommendation } from "../types/api";
import { Card } from "./ui";
import ComparisonList from "./ComparisonList";
import StationEvidence from "./StationEvidence";

type Tab = "grounds" | "stations";

interface Props {
  recommendations: Recommendation[];
  /** Recommendations filtered by the ground search query. */
  searched: Recommendation[];
}

export default function ComparisonTabs({
  recommendations,
  searched,
  tab,
  onTabChange,
}: Props & { tab: Tab; onTabChange: (t: Tab) => void }) {

  return (
    <section id="compare" className="scroll-mt-24">
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-navy-100 px-6 py-4">
          <div className="flex gap-1 rounded-xl bg-navy-50 p-1">
            {(
              [
                { id: "grounds", label: "Ground Comparison", icon: <Scale className="h-3.5 w-3.5" /> },
                { id: "stations", label: "Station Evidence", icon: <RadioTower className="h-3.5 w-3.5" /> },
              ] as const
            ).map((t) => (
              <button
                key={t.id}
                onClick={() => onTabChange(t.id)}
                className={`flex items-center gap-1.5 rounded-lg px-4 py-2 text-sm font-bold transition ${
                  tab === t.id
                    ? "bg-white text-navy-900 shadow-sm"
                    : "text-ink-muted hover:text-navy-700"
                }`}
              >
                {t.icon}
                {t.label}
              </button>
            ))}
          </div>
          <span className="text-[13px] text-ink-muted">
            {tab === "grounds"
              ? `${searched.length} record${searched.length === 1 ? "" : "s"} shown`
              : `${recommendations.length} scored records loaded`}
          </span>
        </div>

        <div className="px-3 pb-4 pt-2 sm:px-5">
          {tab === "grounds" ? (
            <ComparisonList recommendations={searched} />
          ) : (
            <StationEvidence recommendations={recommendations} bare />
          )}
        </div>
      </Card>
    </section>
  );
}
