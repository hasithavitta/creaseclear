import { RefreshCw, Search, MapPin } from "lucide-react";
import { SourceBadge } from "./ui";
import { formatDateTime } from "../lib/format";
import type { DataSource, FetchResult } from "../lib/dataSource";
import type { RecommendationsResponse } from "../types/api";

interface Props {
  source: DataSource;
  result: FetchResult<RecommendationsResponse> | null;
  fallbackReason?: string;
  onRefresh: () => void;
  refreshing: boolean;
  practiceDate: string;
  query: string;
  onQueryChange: (q: string) => void;
}

export default function Header({
  source,
  result,
  fallbackReason,
  onRefresh,
  refreshing,
  practiceDate,
  query,
  onQueryChange,
}: Props) {
  return (
    <header className="flex flex-wrap items-center justify-between gap-4">
      <div className="flex items-center gap-3">
        <div>
          <h1 className="font-display text-[42px] font-bold leading-[1.08] tracking-tight text-navy-900">
            Ground Intelligence
          </h1>
          <p className="mt-1.5 flex items-center gap-1.5 text-[15px] text-ink-muted">
            <MapPin className="h-3.5 w-3.5" />
            Practice planning · {practiceDate}
          </p>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2.5">
        <label className="relative">
          <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-muted" />
          <input
            type="search"
            value={query}
            onChange={(e) => onQueryChange(e.target.value)}
            placeholder="Search grounds…"
            aria-label="Search grounds"
            className="w-48 rounded-xl border border-navy-100 bg-white py-2.5 pl-10 pr-3 text-[15px] text-navy-900 shadow-sm outline-none transition placeholder:text-ink-muted/70 focus:border-coral/50 focus:ring-2 focus:ring-coral/20 sm:w-60"
          />
        </label>

        <SourceBadge source={source} />

        <div className="hidden whitespace-nowrap text-right text-[13px] leading-snug text-ink-muted xl:block">
          <div>
            Updated{" "}
            <span className="font-semibold text-navy-800">
              {result ? formatDateTime(result.fetchedAt) : "—"}
            </span>
          </div>
          {fallbackReason && source === "mock" && (
            <div className="max-w-56 truncate text-amber-700" title={fallbackReason}>
              {fallbackReason}
            </div>
          )}
        </div>

        <button
          onClick={onRefresh}
          disabled={refreshing}
          aria-label="Refresh recommendations"
          className="flex h-10 w-10 items-center justify-center rounded-xl border border-navy-100 bg-white text-navy-700 shadow-sm transition hover:border-coral/50 hover:text-coral disabled:opacity-50"
        >
          <RefreshCw className={`h-5 w-5 ${refreshing ? "animate-spin" : ""}`} />
        </button>
      </div>
    </header>
  );
}
