import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import { rangeQuery, useTimeRange } from "../../lib/timeRange";
import { alertFromRow, type Alert, type AlertRow } from "./alertFeed";
import { MOCK_ALERTS, MOCK_DATA_ENABLED } from "../../app/mockData";

type Feed = { runs: number; total: number; truncated: boolean; alerts: AlertRow[] };
const feedCache = new Map<string, Feed>();

/** Fired when an alert's state changes anywhere, so every place that lists alerts (the page, the header bell) asks again. */
export const ALERTS_CHANGED_EVENT = "tempera-alerts-changed";

/**
 * Alerts of the console's time range and data scope, from GET /api/alerts. `act` changes the state of some of them and
 * then everyone asks again, so what is shown is what the server stored, not a guess at it. `refreshKey` is any value that
 * changes when new evidence may have arrived (the header passes its Run list's signature); `watch` makes it notice new alerts by itself.
 */
export function useAlerts(refreshKey = "", watch = false) {
  const range = useTimeRange();
  const [feed, setFeed] = useState<Feed | null>(() => feedCache.get(range) ?? null);
  const [failed, setFailed] = useState(false);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    let stale = false;
    if (MOCK_DATA_ENABLED) {
      setFeed({ runs: 12, total: MOCK_ALERTS.length, truncated: false, alerts: [] });
      setFailed(false);
      return () => { stale = true; };
    }
    setFeed(feedCache.get(range) ?? null);
    api.getAlerts({ ...rangeQuery(range) })
      .then((next: Feed) => { if (!stale) { feedCache.set(range, next); setFeed(next); setFailed(false); } })
      .catch(() => { if (!stale) setFailed(true); });
    return () => { stale = true; };
  }, [range, tick, refreshKey]);

  // A Run still writing events adds alerts while the page is open: when the count the server reports differs from the one shown, ask again.
  useEffect(() => {
    if (!watch) return undefined;
    const timer = window.setInterval(() => {
      api.getAlerts({ ...rangeQuery(range), limit: 1 })
        .then((next: Feed) => { const shown = feedCache.get(range); if (shown && next.total !== shown.total) setTick((value) => value + 1); })
        .catch(() => undefined);
    }, 4000);
    return () => window.clearInterval(timer);
  }, [watch, range]);

  useEffect(() => {
    const onChanged = () => setTick((value) => value + 1);
    window.addEventListener(ALERTS_CHANGED_EVENT, onChanged);
    return () => window.removeEventListener(ALERTS_CHANGED_EVENT, onChanged);
  }, []);

  const parsedAlerts = useMemo(() => (feed?.alerts ?? []).map(alertFromRow), [feed]);
  const alerts: Alert[] = MOCK_DATA_ENABLED ? MOCK_ALERTS : parsedAlerts;
  const act = useCallback(async (ids: string[], action: "acknowledge" | "reopen", note?: string) => {
    await api.setAlertState({ alert_ids: ids, action, note });
    window.dispatchEvent(new Event(ALERTS_CHANGED_EVENT));
  }, []);
  const judge = useCallback(async (ids: string[], verdict: "true_positive" | "false_positive" | "none") => {
    await api.setAlertVerdict({ alert_ids: ids, verdict });
    window.dispatchEvent(new Event(ALERTS_CHANGED_EVENT));
  }, []);
  const refresh = useCallback(() => window.dispatchEvent(new Event(ALERTS_CHANGED_EVENT)), []);
  return { alerts, loading: MOCK_DATA_ENABLED ? false : !failed && feed == null, failed, truncated: feed?.truncated ?? false, total: MOCK_DATA_ENABLED ? MOCK_ALERTS.length : feed?.total ?? 0, act, judge, refresh };
}
