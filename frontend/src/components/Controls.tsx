import type { ApiSessionAlias, WindowId } from "../types/api";

const SESSION_OPTIONS: { value: ApiSessionAlias; label: string; hint: string }[] = [
  { value: "bowling", label: "Bowling / High Intensity", hint: "HIGH_INTENSITY" },
  { value: "match", label: "Match Simulation", hint: "FULL_MATCH_SIM" },
  { value: "fielding", label: "Fielding / Light Drills", hint: "LIGHT_DRILLS" },
];

const WINDOW_OPTIONS: { value: WindowId | ""; label: string }[] = [
  { value: "", label: "All windows" },
  { value: "EARLY_MORNING", label: "Early Morning · 06–08" },
  { value: "MORNING", label: "Morning · 08–10" },
  { value: "EVENING", label: "Evening · 16–18" },
];

interface Props {
  session: ApiSessionAlias;
  onSessionChange: (s: ApiSessionAlias) => void;
  date: string;
  onDateChange: (d: string) => void;
  windowId: WindowId | "";
  onWindowChange: (w: WindowId | "") => void;
}

const selectClass =
  "rounded-lg border border-navy-200 bg-white px-3 py-2 text-[15px] font-medium text-navy-900 shadow-sm transition focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/30";

export default function Controls({
  session,
  onSessionChange,
  date,
  onDateChange,
  windowId,
  onWindowChange,
}: Props) {
  return (
    <div className="flex flex-wrap items-center gap-x-6 gap-y-3 rounded-2xl border border-navy-100 bg-white px-5 py-3 shadow-[0_1px_3px_rgb(23_32_51/0.05)]">
      <label className="flex items-center gap-2.5 text-xs font-bold uppercase tracking-[0.14em] text-ink-muted">
        Session
        <select
          className={selectClass}
          value={session}
          onChange={(e) => onSessionChange(e.target.value as ApiSessionAlias)}
        >
          {SESSION_OPTIONS.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label} ({o.hint})
            </option>
          ))}
        </select>
      </label>

      <label className="flex items-center gap-2.5 text-xs font-bold uppercase tracking-[0.14em] text-ink-muted">
        Date
        <input
          type="date"
          className={selectClass}
          value={date}
          onChange={(e) => onDateChange(e.target.value)}
        />
      </label>

      <label className="flex items-center gap-2.5 text-xs font-bold uppercase tracking-[0.14em] text-ink-muted">
        Window
        <select
          className={selectClass}
          value={windowId}
          onChange={(e) => onWindowChange(e.target.value as WindowId | "")}
        >
          {WINDOW_OPTIONS.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
      </label>

      <p className="ml-auto hidden text-[13px] text-ink-muted lg:block">
        Filters apply to the ground comparison; window cards always show all windows.
      </p>
    </div>
  );
}
