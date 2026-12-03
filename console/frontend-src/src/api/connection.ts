export type ConnectionStatus = "connected" | "reconnecting" | "failed";

export type ConnectionSnapshot = {
  status: ConnectionStatus;
  lastSuccessAt: number | null;
};

export const BACKEND_CONNECTION_LABELS = {
  notReachable: "Backend not reachable",
  address: "Address",
  lastSuccess: "Last successful response",
  neverConnected: "never connected",
  retry: "Retry",
  retrying: "Retrying",
  secondsAgo: "s ago",
  minutesAgo: "min ago",
  hoursAgo: "hr ago",
} as const;

let snapshot: ConnectionSnapshot = { status: "connected", lastSuccessAt: null };
const listeners = new Set<() => void>();

export function getConnectionSnapshot(): ConnectionSnapshot { return snapshot; }
export function subscribeConnection(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}
function update(next: ConnectionSnapshot) {
  snapshot = next;
  listeners.forEach((listener) => listener());
}
/** One failed request is not an outage: a busy backend, a request cancelled by navigating away or a restart in progress fail one fetch and the next works.
 * The banner shows after this many failures in a row, so it does not flash on and off. */
export const FAILURES_BEFORE_BANNER = 3;
/** The backend answered this recently: failures right after that are a few requests lost under load (a busy page polls a lot), not an outage. */
export const QUIET_AFTER_SUCCESS_MS = 8000;
let failuresInARow = 0;

export function markConnectionSuccess() {
  failuresInARow = 0;
  update({ status: "connected", lastSuccessAt: Date.now() });
}
export function markConnectionFailure(now = Date.now()) {
  failuresInARow += 1;
  const recentlyAnswered = snapshot.lastSuccessAt != null && now - snapshot.lastSuccessAt < QUIET_AFTER_SUCCESS_MS;
  if (failuresInARow >= FAILURES_BEFORE_BANNER && (!recentlyAnswered || snapshot.status === "reconnecting")) update({ ...snapshot, status: "failed" });
}
/** The reader pressed Retry: the next failure is shown at once, since the banner has already been up. */
export function markConnectionRetrying() {
  failuresInARow = FAILURES_BEFORE_BANNER - 1;
  update({ ...snapshot, status: "reconnecting" });
}
