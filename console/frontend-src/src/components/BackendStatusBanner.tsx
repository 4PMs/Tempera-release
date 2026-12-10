import { useEffect, useState, useSyncExternalStore } from "react";
import { api } from "../api/client";
import { API_BASE_URL } from "../api/client";
import { BACKEND_CONNECTION_LABELS, getConnectionSnapshot, markConnectionFailure, markConnectionRetrying, markConnectionSuccess, subscribeConnection } from "../api/connection";
import { Button } from "@/components/ui/button";
import { formatUtc } from "../utils/format";

function relativeTime(timestamp: number | null, now: number): string {
  if (!timestamp) return BACKEND_CONNECTION_LABELS.neverConnected;
  const seconds = Math.max(0, Math.floor((now - timestamp) / 1000));
  if (seconds < 60) return `${seconds}${BACKEND_CONNECTION_LABELS.secondsAgo}`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes} ${BACKEND_CONNECTION_LABELS.minutesAgo}`;
  const hours = Math.floor(minutes / 60);
  return `${hours} ${BACKEND_CONNECTION_LABELS.hoursAgo}`;
}

export function BackendStatusBanner() {
  const connection = useSyncExternalStore(subscribeConnection, getConnectionSnapshot, getConnectionSnapshot);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 30000);
    return () => clearInterval(timer);
  }, []);
  if (connection.status === "connected") return null;
  const retrying = connection.status === "reconnecting";
  const lastSuccess = relativeTime(connection.lastSuccessAt, now);
  const absolute = connection.lastSuccessAt ? formatUtc(connection.lastSuccessAt) : BACKEND_CONNECTION_LABELS.neverConnected;
  const retry = () => {
    markConnectionRetrying();
    // The probe is deliberately untracked elsewhere (a missing environment service
    // is not an outage); this button is about the console itself, so report its result.
    api.getEnvStatus().then(() => markConnectionSuccess()).catch(() => markConnectionFailure());
  };
  return <div className="sticky top-0 z-20 flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-destructive/40 bg-destructive/10 px-4 py-2 text-sm" role="alert">
    <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-4 gap-y-0.5">
      <strong className="text-destructive">{BACKEND_CONNECTION_LABELS.notReachable}</strong>
      <span className="text-muted-foreground">{BACKEND_CONNECTION_LABELS.address}: <code className="font-mono text-xs">{API_BASE_URL}</code></span>
      <span className="text-muted-foreground" title={absolute}>{BACKEND_CONNECTION_LABELS.lastSuccess}: {lastSuccess}</span>
    </div>
    <Button type="button" variant="outline" size="sm" disabled={retrying} onClick={retry}>
      {retrying && <i className="size-3 animate-spin rounded-full border-2 border-current border-t-transparent" aria-hidden="true" />}
      {retrying ? BACKEND_CONNECTION_LABELS.retrying : BACKEND_CONNECTION_LABELS.retry}
    </Button>
  </div>;
}
