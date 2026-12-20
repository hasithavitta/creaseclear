import { ShieldAlert } from "lucide-react";

export default function DisclaimerFooter() {
  return (
    <footer className="border-t border-navy-100 bg-white">
      <div className="mx-auto max-w-6xl px-6 py-8">
        <div className="mb-3 flex items-center gap-2">
          <ShieldAlert className="h-4 w-4 text-ink-muted" />
          <h3 className="text-[13px] font-bold uppercase tracking-[0.14em] text-ink-muted">
            Important disclaimers
          </h3>
        </div>
        <ul className="grid gap-2.5 text-[13px] leading-relaxed text-ink-muted sm:grid-cols-2">
          <li>
            <span className="font-bold text-navy-700">Not an official AQI: </span>
            Effective AQI is an internal decision-support ranking score, not a
            regulatory or medical measurement.
          </li>
          <li>
            <span className="font-bold text-navy-700">Heuristic confidence: </span>
            Confidence percentage is a deterministic operational heuristic based on
            freshness, station count and nearby agreement — not a calibrated
            statistical probability.
          </li>
          <li>
            <span className="font-bold text-navy-700">Prototype thresholds: </span>
            Session AQI thresholds and confidence penalties are engineering
            assumptions, not medically validated exposure or participation limits.
          </li>
          <li>
            <span className="font-bold text-navy-700">Simulated data: </span>
            Records labeled SIMULATED are deterministic demonstration scenarios,
            not actual environmental measurements. AQI values shown are not labeled
            with any national AQI standard (e.g. CPCB National AQI).
          </li>
        </ul>
      </div>
    </footer>
  );
}
