import { useEffect, useState } from "react";

// A single clock per Run, not a private setInterval per panel. Each panel used to start its own timer at whatever
// moment it happened to mount, so five panels that all "poll every 3s" actually polled on five different offsets —
// the page's numbers changed in a constant drizzle instead of updating together. Every subscriber here ticks on the
// same beat, so a panel that wants "every 3s" fires on the same instant as another panel that also wants "every 3s",
// and a panel that wants "every 15s" still falls on that same grid, just less often.
const BEAT_MS = 500;
type Entry = { tick: number; timer: number; listeners: Set<(tick: number) => void> };
const beats = new Map<string, Entry>();

function join(runId: string, listener: (tick: number) => void): () => void {
  let entry = beats.get(runId);
  if (!entry) {
    entry = { tick: 0, listeners: new Set(), timer: 0 };
    entry.timer = window.setInterval(() => {
      entry!.tick += 1;
      entry!.listeners.forEach((fn) => fn(entry!.tick));
    }, BEAT_MS);
    beats.set(runId, entry);
  }
  entry.listeners.add(listener);
  return () => {
    entry!.listeners.delete(listener);
    if (entry!.listeners.size === 0) { window.clearInterval(entry!.timer); beats.delete(runId); }
  };
}

/** The shared beat's current count for this Run, or 0 while inactive. Ticks every `BEAT_MS`; combine with `onBeat`. */
export function useRunPulse(runId: string, active: boolean): number {
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (!active) { setTick(0); return undefined; }
    return join(runId, setTick);
  }, [runId, active]);
  return tick;
}

/**
 * Runs `fn` once on mount (while active) and again every time the shared beat passes a multiple of `everyMs`
 * (rounded to the nearest beat) — the replacement for a panel's own `setInterval(fn, everyMs)`, phase-locked to
 * every other panel that also calls this for the same Run.
 */
export function useOnPulse(runId: string, active: boolean, everyMs: number, fn: () => void): void {
  const every = Math.max(1, Math.round(everyMs / BEAT_MS));
  const tick = useRunPulse(runId, active);
  useEffect(() => { if (active) fn(); }, [runId, active]);
  useEffect(() => { if (active && tick > 0 && tick % every === 0) fn(); }, [tick, every, active]);
}
