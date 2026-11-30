import { useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import { rangeQuery, useTimeRange } from "../../lib/timeRange";
import type { PageRun } from "../run-history/types";
import { eventsFromFeed, sortNewestFirst, type AgentEvent, type FeedRow } from "./events";

type Feed = { runs: number; total: number; truncated: boolean; events: FeedRow[] };

/**
 * Agent events of the most recent `window` Runs, from one GET /api/events call. It does not wait for the Run list (the call
 * needs nothing from it). It asks again when the newest Runs change (one appears, or a running one finishes) and when the
 * console time range or data scope change, not on every refresh of the Run list; a response that arrives after the
 * request changed again is dropped.
 */
export function useAgentEvents(runs: PageRun[], window: number, limit = 1000) {
  // Stands in for "the newest Runs changed": same ids in the same states means the evidence is the same.
  const signature = useMemo(
    () => [...runs].sort((a, b) => (b.started_at ?? "").localeCompare(a.started_at ?? "")).slice(0, window).map((run) => `${run.run_id}:${run.status}:${run.step ?? ""}`).join("|"),
    [runs, window],
  );
  const range = useTimeRange();
  const [feed, setFeed] = useState<Feed | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let stale = false;
    api.getEvents({ runs: window, limit, ...rangeQuery(range) })
      .then((next: Feed) => { if (!stale) { setFeed(next); setFailed(false); } })
      .catch(() => { if (!stale) setFailed(true); });
    return () => { stale = true; };
  }, [signature, window, limit, range]);

  const events: AgentEvent[] = useMemo(() => sortNewestFirst(eventsFromFeed(feed?.events ?? [])), [feed]);
  return { events, loading: !failed && feed == null, failed, runCount: feed?.runs ?? 0, total: feed?.total ?? 0, truncated: feed?.truncated ?? false };
}
