import { useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import type { LiveStatus } from "../../types/live";
import type { RunDetailAction, RunDetailOverlay } from "../run-detail/types";

export type LogLine = { timestamp?: string | null; source?: string; kind?: string; text: string; detail?: unknown };
export type ShellCommand = { timestamp?: string | null; seq?: number | null; command: string; stdout: string; stderr: string; exit_code?: number | null; status?: string | null; error?: string | null };

const POLL_MS = 2500;

/**
 * What the live page shows of one Run: the stream's status (step, tokens, elapsed), and the actions, capability stages, log
 * lines and shell commands, read again every few seconds while the Run is live and once more when it ends. A late answer for
 * another Run is dropped.
 */
export function useRunMonitor(runId: string, active: boolean) {
  const [status, setStatus] = useState<LiveStatus>();
  const [contract, setContract] = useState<Record<string, any>>();
  const [usage, setUsage] = useState<Record<string, any>>();
  // What the stream has said so far, and what the Run's record says. Shown together, the stream's rows count only until the record has caught up
  // with them: a step is one row, not one from each.
  const [live, setLive] = useState<RunDetailAction[]>([]);
  const [saved, setSaved] = useState<RunDetailAction[]>([]);
  const [overlay, setOverlay] = useState<RunDetailOverlay>();
  const [log, setLog] = useState<LogLine[]>([]);
  const [shell, setShell] = useState<ShellCommand[]>([]);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    setStatus(undefined); setContract(undefined); setUsage(undefined); setLive([]); setSaved([]); setOverlay(undefined); setLog([]); setShell([]); setLoaded(false);
  }, [runId]);

  useEffect(() => {
    if (!active) return undefined;
    const source = api.stream(runId, setStatus, (kind, data) => {
      if (kind === "agent" && data && typeof data === "object") {
        const record = data as { event?: string; timestamp?: string; action?: unknown };
        if (record.event === "model_response") {
          // The stream sends the Run's earlier events again each time it connects; the moment an event happened is what tells a repeat from a new one.
          const happened = record.timestamp ? Date.parse(record.timestamp) : Number.NaN;
          const seq = Number.isNaN(happened) ? Date.now() : happened;
          const action = typeof record.action === "object" && record.action ? record.action as Record<string, unknown> : {};
          const word = (value: unknown) => (typeof value === "string" && value ? value : undefined);
          // The page reads the request and the reason from the row itself, not from the raw action: without them the row is an empty bubble.
          const next: RunDetailAction = {
            seq,
            action_id: `agent-${record.timestamp ?? seq}`,
            timestamp: record.timestamp,
            phase: "proposed",
            source: "agent",
            event_kind: "agent",
            raw_action: action,
            method: word(action.method),
            path: word(action.path),
            thought: word(action.note) ?? (action.action === "done" ? word(action.summary) : undefined),
            request_body: action.body,
          };
          setLive((current) => (current.some((row) => row.action_id === next.action_id) ? current : [...current, next]));
        }
      } else if (kind === "action" && data && typeof data === "object") {
        const record = data as { seq?: number; timestamp?: string; op?: string; target?: string; url?: string; ok?: boolean; error?: string };
        if (typeof record.seq === "number") {
          const seq = record.seq;
          const next: RunDetailAction = {
            seq,
            action_id: `browser-${record.seq}`,
            timestamp: record.timestamp,
            phase: "executed",
            source: "browser",
            event_kind: "browser",
            path: record.target,
            raw_action: { action: "browser", op: record.op, target: record.target, url: record.url },
            decision: record.ok === false ? "denied" : "allowed",
            decision_reason: record.error,
          };
          setLive((current) => current.some((action) => action.seq === seq) ? current : [...current, next].sort((a, b) => a.seq - b.seq));
        }
      } else if (kind === "log" && data && typeof data === "object") {
        const record = data as { timestamp?: string; level?: string; message?: string; payload?: unknown };
        setLog((current) => [...current, {
          timestamp: record.timestamp,
          source: "COORDINATOR",
          kind: record.level,
          text: record.message ?? "",
          detail: record.payload,
        }].slice(-1000));
      } else if (kind === "terminal" && data && typeof data === "object") {
        setStatus((current) => ({ ...current, ...(data as LiveStatus) }));
        source.close();
      } else if (kind === "stream_error" && data && typeof data === "object") {
        const error = data as { message?: string };
        setLog((current) => [...current, {
          source: "STREAM",
          kind: "error",
          text: error.message ?? "실시간 스트림 오류",
        }].slice(-1000));
      }
    });
    return () => source.close();
  }, [runId, active]);

  useEffect(() => {
    let stale = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const load = async () => {
      const [batch, nextContract, nextUsage, nextActions, nextOverlay, nextLog, nextShell] = await Promise.all([
        api.getBatch(runId).catch(() => undefined),
        api.getRunContract(runId).catch(() => undefined),
        api.getUsage(runId).catch(() => undefined),
        api.getActions(runId).catch(() => undefined),
        api.getOverlay(runId).catch(() => undefined),
        api.getLog(runId).catch(() => undefined),
        api.getTerminal(runId).catch(() => undefined),
      ]);
      if (stale) return;
      const row = batch && typeof batch === "object" && Array.isArray((batch as { runs?: unknown[] }).runs)
        ? (batch as { runs: LiveStatus[] }).runs[0] : undefined;
      if (row) setStatus((current) => ({ ...current, ...row }));
      if (nextContract && typeof nextContract === "object") setContract(nextContract as Record<string, any>);
      if (nextUsage && typeof nextUsage === "object") setUsage(nextUsage as Record<string, any>);
      if (Array.isArray(nextActions) && nextActions.length > 0) setSaved(nextActions);
      if (nextOverlay) setOverlay(nextOverlay);
      if (Array.isArray(nextLog) && nextLog.length > 0) setLog(nextLog);
      if (Array.isArray(nextShell) && nextShell.length > 0) setShell(nextShell);
      setLoaded(true);
      if (active) timer = setTimeout(load, POLL_MS);
    };
    void load();
    return () => { stale = true; if (timer) clearTimeout(timer); };
  }, [runId, active]);

  const actions = useMemo(() => {
    if (!active && saved.length > 0) return saved;
    const stamp = (row: RunDetailAction) => (typeof row.timestamp === "number" ? row.timestamp : row.timestamp ? Date.parse(row.timestamp) : Number.NaN);
    const known = Math.max(0, ...saved.map(stamp).filter((value) => !Number.isNaN(value)));
    // The stream is ahead of the record only for rows newer than the newest one the record holds.
    const ahead = live.filter((row) => { const at = stamp(row); return Number.isNaN(at) ? saved.length === 0 : at > known; });
    // Whatever way a row came, one step is shown once: the same moment with the same action is the same step.
    const seen = new Set<string>();
    return [...saved, ...ahead].filter((row) => {
      if (row.source !== "agent" || row.timestamp == null || !row.raw_action || Object.keys(row.raw_action).length === 0) return true;
      const key = `${row.timestamp}|${JSON.stringify(row.raw_action)}`;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
  }, [active, saved, live]);
  return { status, contract, usage, actions, overlay, log, shell, loaded };
}
