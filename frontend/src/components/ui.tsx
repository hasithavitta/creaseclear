/** Shared presentational atoms: verdict pills, badges, cards, empty states. */

import type { DataMode, Verdict } from "../types/api";
import type { DataSource as Ds } from "../lib/dataSource";

const VERDICT_STYLES: Record<Verdict, string> = {
  GO: "bg-accent-soft text-accent-dark ring-accent/40",
  CAUTION: "bg-amber-100 text-amber-800 ring-amber-300",
  HOLD: "bg-coral-soft text-coral ring-coral/40",
  UNVERIFIED: "bg-navy-100 text-ink-muted ring-navy-200",
};

const VERDICT_DOT: Record<Verdict, string> = {
  GO: "bg-accent",
  CAUTION: "bg-amber-500",
  HOLD: "bg-coral",
  UNVERIFIED: "bg-navy-400",
};

export function VerdictPill({ verdict, large = false }: { verdict: Verdict; large?: boolean }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full font-bold ring-1 ring-inset ${
        large ? "px-4 py-1.5 text-sm" : "px-3 py-1 text-[13px]"
      } ${VERDICT_STYLES[verdict]}`}
    >
      <span className={`rounded-full ${large ? "h-2 w-2" : "h-1.5 w-1.5"} ${VERDICT_DOT[verdict]}`} />
      {verdict}
    </span>
  );
}

const DATA_MODE_STYLES: Record<DataMode, string> = {
  LIVE: "bg-sky-100 text-sky-800",
  CACHED: "bg-grape-soft text-grape",
  SIMULATED: "bg-fuchsia-100 text-fuchsia-800",
};

export function DataModeBadge({ mode }: { mode: DataMode | null }) {
  if (!mode) return null;
  return (
    <span
      className={`inline-flex items-center rounded-lg px-2 py-1 text-xs font-bold uppercase tracking-wide ${DATA_MODE_STYLES[mode]}`}
    >
      {mode === "SIMULATED" ? "Simulated" : mode}
    </span>
  );
}

export function SourceBadge({ source }: { source: Ds }) {
  return source === "live" ? (
    <span className="inline-flex items-center gap-1.5 rounded-full bg-accent px-3 py-1 text-xs font-bold text-navy-950">
      <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-navy-950/60" />
      LIVE API
    </span>
  ) : (
    <span className="inline-flex items-center gap-1.5 rounded-full bg-navy-800 px-3 py-1 text-xs font-bold text-amber-300 ring-1 ring-amber-400/40">
      MOCK FIXTURES
    </span>
  );
}

export function Card({
  children,
  className = "",
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={`rounded-2xl border border-navy-100 bg-white shadow-[0_1px_3px_rgb(23_32_51/0.06),0_8px_24px_-12px_rgb(23_32_51/0.12)] ${className}`}
    >
      {children}
    </div>
  );
}

export function SectionCard({
  id,
  title,
  subtitle,
  children,
  actions,
  className = "",
}: {
  id?: string;
  title: string;
  subtitle?: string;
  children: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
}) {
  return (
    <section id={id} className={`scroll-mt-24 ${className}`}>
      <Card>
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-navy-100/80 px-7 py-6">
          <div>
            <h2 className="font-display text-2xl font-semibold tracking-tight text-navy-900">{title}</h2>
            {subtitle && <p className="mt-1 text-sm leading-snug text-ink-muted">{subtitle}</p>}
          </div>
          {actions}
        </header>
        <div className="px-7 pb-6 pt-2">{children}</div>
      </Card>
    </section>
  );
}

export function EmptyState({ title, body }: { title: string; body: string }) {
  return (
    <div className="rounded-xl border border-dashed border-navy-200 bg-navy-50/50 px-6 py-10 text-center">
      <p className="text-[15px] font-semibold text-navy-800">{title}</p>
      <p className="mx-auto mt-1.5 max-w-md text-[13px] leading-relaxed text-ink-muted">{body}</p>
    </div>
  );
}
