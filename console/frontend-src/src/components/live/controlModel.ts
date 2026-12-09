/** Shape of GET /api/runs/{id}/control (console/backend/main.py `_control_view`). */
export type PendingAction = { step: number; action?: { method?: string; path?: string } | null; thought?: string | null; requested_at?: string | null };
export type RunControl = { supported: boolean; status: string | null; paused: boolean; pausing?: boolean; paused_at: string | null; mode: string; pending: PendingAction | null; hold_reason: string | null; events: { at?: string; type?: string }[] };

export type PauseButton = "pause" | "pausing" | "resume" | "none";

/**
 * Which button the header shows. Only a Run that is going can be paused, and a paused one can be resumed even if the list has
 * stopped calling it live; where the Coordinator has no run control there is no button rather than one that cannot work.
 */
export function pauseButton(control: RunControl | undefined, live: boolean): PauseButton {
  if (!control?.supported) return "none";
  if (control.paused) return "resume";
  if (control.pausing) return "pausing";
  return live ? "pause" : "none";
}

/** How long it has been paused, as "3분" / "1시간 4분" (seconds under a minute are not worth a number). Empty when unknown. */
export function pausedFor(since: string | null | undefined, now: number): string {
  const start = since ? Date.parse(since) : Number.NaN;
  if (Number.isNaN(start)) return "";
  const minutes = Math.max(0, Math.floor((now - start) / 60000));
  if (minutes < 1) return "";
  const hours = Math.floor(minutes / 60);
  return hours ? (minutes % 60 ? `${hours}h ${minutes % 60}m` : `${hours}h`) : `${minutes}m`;
}
