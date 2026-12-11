import { useEffect, useState } from "react";
import { useEnvironment } from "../../app/environment";
import { rangeQuery, useTimeRange } from "../../lib/timeRange";
import { api } from "../../api/client";
import type { EnvironmentFindings } from "./findingsFeed";
import { MOCK_DATA_ENABLED, MOCK_FINDINGS } from "../../app/mockData";

/**
 * The home page's data: the environment chosen in the sidebar and what the red team reached in it. The header's time range narrows
 * every Run counted. A late answer to an old question is dropped.
 */
export function useFindings(refreshKey: string, enabled = true) {
  const { environments, environment } = useEnvironment();
  const range = useTimeRange();
  const [data, setData] = useState<EnvironmentFindings | null>(null);
  const [failed, setFailed] = useState(false);
  const [tick, setTick] = useState(0);
  const [updatedAt, setUpdatedAt] = useState<number | null>(null);

  useEffect(() => {
    if (!environment || !enabled) return;
    let stale = false;
    if (MOCK_DATA_ENABLED) {
      setData({ ...MOCK_FINDINGS, environment });
      setFailed(false);
      setUpdatedAt(Date.now());
      return () => { stale = true; };
    }
    api.getEnvironmentFindings(environment, { patch_id: "none", ...rangeQuery(range) })
      .then((next: EnvironmentFindings) => { if (!stale) { setData(next); setFailed(false); setUpdatedAt(Date.now()); } })
      .catch(() => { if (!stale) setFailed(true); });
    return () => { stale = true; };
  }, [environment, range, refreshKey, tick, enabled]);

  const ready = environments != null && (environment == null || data?.environment === environment);
  return { environments: environments ?? [], environment, empty: environments != null && environments.length === 0, data: ready ? data : null, loading: !ready && !failed, failed, updatedAt, reload: () => { setFailed(false); setTick((value) => value + 1); } };
}
