/**
 * Time-aware practice-window helpers.
 *
 * Window clock times are defined in each ground's local timezone
 * (backend default: Asia/Kolkata — see window_config.py). These helpers
 * classify a (practice_date, window) pair as "elapsed", "live", or
 * "upcoming" so the UI never presents a past window as an upcoming
 * recommendation. Historical dates still return full comparisons — every
 * window is simply marked elapsed.
 */

import type { Recommendation, WindowId } from "../types/api";

export const DEFAULT_WINDOW_TIMEZONE = "Asia/Kolkata";

export interface WindowDef {
  id: WindowId;
  label: string;
  start: string; // "HH:MM" local
  end: string; // "HH:MM" local
}

export const WINDOW_DEFS: WindowDef[] = [
  { id: "EARLY_MORNING", label: "Early Morning", start: "06:00", end: "08:00" },
  { id: "MORNING", label: "Morning", start: "08:00", end: "10:00" },
  { id: "EVENING", label: "Evening", start: "16:00", end: "18:00" },
];

export type WindowStatus = "elapsed" | "live" | "upcoming";

function toMinutes(hhmm: string): number {
  const [h, m] = hhmm.split(":").map(Number);
  return h * 60 + m;
}

/** "YYYY-MM-DD" and minutes-since-midnight for `now` in `timeZone`. */
function nowInZone(now: Date, timeZone: string): { date: string; minutes: number } {
  try {
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    }).formatToParts(now);
    const get = (t: string) => parts.find((p) => p.type === t)?.value ?? "";
    return {
      date: `${get("year")}-${get("month")}-${get("day")}`,
      minutes: Number(get("hour")) * 60 + Number(get("minute")),
    };
  } catch {
    // Invalid timezone — fall back to Asia/Kolkata once.
    if (timeZone !== DEFAULT_WINDOW_TIMEZONE) {
      return nowInZone(now, DEFAULT_WINDOW_TIMEZONE);
    }
    const d = now;
    const pad = (n: number) => String(n).padStart(2, "0");
    return {
      date: `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`,
      minutes: d.getHours() * 60 + d.getMinutes(),
    };
  }
}

/**
 * Classify a window on a practice date.
 * - practice_date before today (in ground tz) → "elapsed"
 * - after today → "upcoming"
 * - same day → compare local minutes against window bounds
 */
export function getWindowStatus(
  windowId: WindowId,
  practiceDate: string | null,
  timeZone: string | null | undefined,
  now: Date = new Date(),
): WindowStatus {
  const def = WINDOW_DEFS.find((w) => w.id === windowId);
  if (!def || !practiceDate) return "upcoming";

  const tz = timeZone?.trim() || DEFAULT_WINDOW_TIMEZONE;
  const { date: todayStr, minutes: nowMin } = nowInZone(now, tz);

  if (practiceDate < todayStr) return "elapsed";
  if (practiceDate > todayStr) return "upcoming";

  const startMin = toMinutes(def.start);
  const endMin = toMinutes(def.end);
  if (nowMin >= endMin) return "elapsed";
  if (nowMin < startMin) return "upcoming";
  return "live";
}

/** True when a recommendation's window has already ended (or n/a → false). */
export function isRecommendationElapsed(rec: Recommendation, now: Date = new Date()): boolean {
  if (!rec.window_id) return false; // current-observation records are "now"
  return getWindowStatus(rec.window_id, rec.practice_date, rec.timezone, now) === "elapsed";
}

export const WINDOW_STATUS_LABELS: Record<WindowStatus, string> = {
  elapsed: "Elapsed",
  live: "In progress",
  upcoming: "Upcoming",
};
