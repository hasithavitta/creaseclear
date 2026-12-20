import { useState } from "react";
import { Check, ClipboardCopy, ShieldAlert, Sparkles } from "lucide-react";
import type { Recommendation } from "../types/api";
import { getGroundDisplayName, getGroundMeta } from "../lib/groundMeta";
import { formatAqi, formatConfidencePct, formatWindowRange } from "../lib/format";
import { SectionCard } from "./ui";

interface Props {
  best: Recommendation | null;
  sessionLabel: string;
  practiceDate: string;
  blockedReason?: string;
}

export default function CaptainAdvisory({
  best,
  sessionLabel,
  practiceDate,
  blockedReason,
}: Props) {
  const [copied, setCopied] = useState(false);

  if (!best) {
    return (
      <SectionCard id="about" title="Captain Advisory" subtitle="Plain-language summary for team management.">
        <div className="flex items-start gap-3 rounded-2xl border border-navy-100 bg-navy-50/60 p-5">
          <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-ink-muted" />
          <p className="text-[15px] leading-relaxed text-navy-800">
            <span className="font-bold">No eligible window.</span>{" "}
            {blockedReason ??
              `Every scored (ground, window) candidate for ${sessionLabel} on ${practiceDate} is HOLD or UNVERIFIED. Recommend postponing outdoor practice or switching to an indoor session until fresher data is available.`}
          </p>
        </div>
      </SectionCard>
    );
  }

  const meta = getGroundMeta(best.ground_id);
  const windowLabel = best.window_id?.replace(/_/g, " ").toLowerCase() ?? "current conditions";
  const timeRange =
    best.window_start && best.window_end
      ? ` (${formatWindowRange(best.window_start, best.window_end)} ${best.timezone ?? ""})`
      : "";

  const warnings: string[] = [];
  if (best.flags.includes("STALE_DATA")) warnings.push("contributing data is stale");
  if (best.flags.includes("HIGH_VARIANCE")) warnings.push("nearby stations disagree (high variance)");
  if (best.flags.includes("SINGLE_STATION")) warnings.push("based on a single station");
  if (best.flags.includes("NO_VALID_DATA")) warnings.push("no valid data — treat as unverified");
  if (best.confidence !== "HIGH")
    warnings.push(`confidence is ${best.confidence.toLowerCase()} (${formatConfidencePct(best.confidence_percentage)} heuristic)`);
  if (best.data_mode === "SIMULATED")
    warnings.push("scenario is simulated, not a live measurement");

  const advisory = [
    `CreaseClear advisory — ${sessionLabel} on ${practiceDate}:`,
    `Recommended: ${getGroundDisplayName(best.ground_id)}${meta.city ? `, ${meta.city}` : ""}, ${windowLabel}${timeRange}.`,
    `Verdict ${best.verdict}: Effective AQI ${formatAqi(best.effective_aqi)} (estimated ${formatAqi(best.estimated_aqi)} + ${best.confidence_penalty ?? 0} confidence penalty). Confidence ${formatConfidencePct(best.confidence_percentage)}.`,
    warnings.length ? `Uncertainty notes: ${warnings.join("; ")}.` : "No major uncertainty flags.",
    best.data_mode === "SIMULATED"
      ? "DATA SOURCE: SIMULATED — synthetic demonstration scenario, not an actual environmental measurement."
      : best.data_mode === "CACHED"
        ? "DATA SOURCE: CACHED — previously retrieved forecast data."
        : "DATA SOURCE: LIVE — current API response.",
    "Effective AQI is an internal decision-support score, not an official AQI reading.",
  ].join("\n");

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(advisory);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      /* clipboard unavailable */
    }
  };

  return (
    <SectionCard
      id="about"
      title="Captain Advisory"
      subtitle="Plain-language summary for team management."
      actions={
        <button
          onClick={copy}
          className="inline-flex items-center gap-1.5 rounded-lg bg-navy-900 px-4 py-2.5 text-[13px] font-bold text-white shadow-sm transition hover:bg-navy-800"
        >
          {copied ? <Check className="h-3.5 w-3.5 text-accent" /> : <ClipboardCopy className="h-3.5 w-3.5" />}
          {copied ? "Copied" : "Copy advisory"}
        </button>
      }
    >
      <div
        className={`flex items-start gap-5 rounded-2xl border p-6 ${
          best.data_mode === "SIMULATED"
            ? "border-fuchsia-200 bg-gradient-to-br from-fuchsia-50/80 to-white"
            : "border-accent/30 bg-gradient-to-br from-accent-soft/70 to-white"
        }`}
      >
        <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-navy-900 text-accent">
          <Sparkles className="h-5 w-5" />
        </div>
        <div className="text-[15px] leading-relaxed text-navy-800">
          <p>
            <span className="font-extrabold">{getGroundDisplayName(best.ground_id)}</span>
            {meta.city ? ` (${meta.city})` : ""} is the top pick for{" "}
            <span className="font-semibold">{sessionLabel}</span> on{" "}
            <span className="font-semibold">{practiceDate}</span>, window{" "}
            <span className="font-semibold capitalize">{windowLabel}</span>
            {timeRange} — verdict{" "}
            <span className="font-extrabold">{best.verdict}</span> at Effective AQI{" "}
            <span className="font-extrabold tabular-nums">{formatAqi(best.effective_aqi)}</span>.
          </p>
          {warnings.length > 0 && (
            <p className="mt-2 text-[13px] text-amber-800">
              <span className="font-bold">Uncertainty notes:</span>{" "}
              {warnings.join("; ")}.
            </p>
          )}
          {best.data_mode === "SIMULATED" && (
            <p className="mt-2.5 rounded-lg bg-fuchsia-100 px-3.5 py-2 text-xs font-bold uppercase tracking-wide text-fuchsia-800">
              Simulated data — synthetic scenario, not an actual environmental measurement
            </p>
          )}
          <p className="mt-2.5 text-[13px] italic text-ink-muted">
            Operational indicator only — not a medical or guaranteed safety clearance.
          </p>
        </div>
      </div>
    </SectionCard>
  );
}
