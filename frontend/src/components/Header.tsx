import { RefreshCw } from "lucide-react";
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
}

export default function Header({
  source,
  result,
  fallbackReason,
  onRefresh,
  refreshing,
  practiceDate,
}: Props) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-extrabold tracking-tight text-navy-900">
          Ground Intelligence
        </h1>
        <p className="mt-0.5 text-sm text-ink-muted">
          Find the most reliable ground and practice window — {practiceDate}
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <SourceBadge source={source} />
        <div className="text-right text-[11px] leading-tight text-ink-muted">
          <div>
            Updated{" "}
            <span className="font-semibold text-navy-800">
              {result ? formatDateTime(result.fetchedAt) : "—"}
            </span>
          </div>
          {fallbackReason && source === "mock" && (
            <div className="max-w-64 truncate text-amber-700" title={fallbackReason}>
              {fallbackReason}
            </div>
          )}
        </div>
        <button
          onClick={onRefresh}
          disabled={refreshing}
          className="inline-flex items-center gap-1.5 rounded-lg border border-navy-200 bg-white px-3 py-2 text-xs font-semibold text-navy-800 shadow-sm transition hover:border-navy-300 hover:bg-navy-50 disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>
    </header>
  );
}
