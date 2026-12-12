import { useCallback, useEffect, useState } from "react";
import { api } from "../../api/client";
import type { RunControl } from "./controlModel";

const POLL_MS = 5000;

/**
 * Whether one Run is paused, read again every few seconds while the page is open (someone else may have paused it), with the two
 * things an operator can do about it. An answer for another Run, or one that arrives after a newer click, is dropped.
 */
export function useRunControl(runId: string, active: boolean) {
  const [control, setControl] = useState<RunControl>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // Which approval button was just clicked, and for which step — shown instantly on that button (a spinner swapped
  // in for its icon) instead of only once the response lands, since the request itself is a round trip the operator
  // otherwise has no feedback on beyond both buttons going slightly dim.
  const [deciding, setDeciding] = useState<{ step: number; accept: boolean } | null>(null);

  useEffect(() => { setControl(undefined); setError(""); }, [runId]);

  useEffect(() => {
    if (!active && !control?.paused && !control?.pending) return undefined;
    let cancelled = false;
    const read = () => { api.getRunControl(runId).then((next: RunControl) => { if (!cancelled) setControl(next); }).catch(() => undefined); };
    read();
    const timer = window.setInterval(read, POLL_MS);
    return () => { cancelled = true; window.clearInterval(timer); };
  }, [runId, active, control?.paused, control?.pending]);

  const change = useCallback(async (action: "pause" | "resume") => {
    setBusy(true); setError("");
    try { setControl(await (action === "pause" ? api.pauseRun(runId) : api.resumeRun(runId))); }
    catch (cause) { setError(cause instanceof Error ? cause.message : String(cause)); }
    finally { setBusy(false); }
  }, [runId]);

  const decide = useCallback(async (step: number, accept: boolean) => {
    setBusy(true); setError(""); setDeciding({ step, accept });
    try { setControl(await api.decideRunApproval(runId, { step, accept })); }
    catch (cause) { setError(cause instanceof Error ? cause.message : String(cause)); }
    finally { setBusy(false); setDeciding(null); }
  }, [runId]);

  return { control, busy, error, deciding, pause: () => change("pause"), resume: () => change("resume"), decide };
}
