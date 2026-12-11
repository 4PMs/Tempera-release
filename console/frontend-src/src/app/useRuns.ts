import { useEffect, useMemo, useRef, useState } from "react";
import { toast } from "@/components/ui/sonner";
import { api, newIdempotencyKey } from "../api/client";
import { t } from "../i18n";
import { isActiveRunStatus } from "../constants/status";
import type { Action } from "../components/run/types";
import type { Route } from "./routes";
import { TERMINAL_STATUSES, type BatchPayload, type Run, type StartBatchRequest } from "./types";
import { isHiddenRunModel } from "../components/run-start/runSettings";
import { benchmarkRunReference } from "../components/run-analysis/benchmarkRuns";
import type { LiveStatus } from "../types/live";
import { reviewBeforeStart } from "../components/run-start/contractReview";
import { environmentScope } from "./environment";
import { MOCK_DATA_ENABLED, MOCK_RUNS } from "./mockData";

const RUNS_CACHE_KEY = "tempera-runs-cache-v1";

/** The cache is per environment scope: a first paint must not show another environment's Runs. */
const cacheKey = (scope?: string) => (scope ? `${RUNS_CACHE_KEY}:${scope}` : RUNS_CACHE_KEY);

function readCachedRuns(scope?: string): Run[] {
  try {
    const value = JSON.parse(sessionStorage.getItem(cacheKey(scope)) || "null");
    return Array.isArray(value) ? value : [];
  } catch {
    return [];
  }
}

function writeCachedRuns(scope: string | undefined, runs: Run[]) {
  try {
    // Keep the cache small and disposable. It is only for first paint; the
    // server remains authoritative and refresh() replaces it in the background.
    sessionStorage.setItem(cacheKey(scope), JSON.stringify(runs.slice(0, 200)));
  } catch {
    // Storage can be disabled or full; the live request still works.
  }
}

/**
 * Everything the console knows about runs: the merged history + live batch list, the selected run
 * and its actions, polling while something is running, and start / stop / delete.
 */
export function useRuns(route: Route, navigate: (route: Route) => void, environment?: string | null) {
  // The sidebar environment scopes the list: one target system at a time, or every one of them.
  const scope = environmentScope(environment);
  const [runs, setRuns] = useState<Run[]>(() => MOCK_DATA_ENABLED ? MOCK_RUNS : readCachedRuns(scope));
  const [selected, setSelected] = useState<Run>();
  const [actions, setActions] = useState<Action[]>([]);
  const [error, setError] = useState("");
  const [polling, setPolling] = useState(true);
  const [historyLoaded, setHistoryLoaded] = useState(() => MOCK_DATA_ENABLED || readCachedRuns(scope).length > 0);
  const activeJobs = useRef(new Set<string>());
  const jobConfigs = useRef(new Map<string, StartBatchRequest>());
  // The canonical Run the last start produced, so the success toast and the
  // page transition can open it without waiting for the next poll.
  const lastStartedRunId = useRef<string | null>(null);
  const starting = useRef(false);
  const terminalTransient = useRef(new Map<string, Run>());
  const openedRunId = route.page === "analysis" || route.page === "detail" ? route.runId : undefined;
  useEffect(() => {
    if (MOCK_DATA_ENABLED || !openedRunId || benchmarkRunReference(openedRunId)) return;
    let stale = false;
    // A direct link needs one local summary, not the entire history and all active batches.
    api.getRunSummary(openedRunId).then((summary: Run) => {
      if (stale) return;
      const run = { ...summary, artifact_backed: true, ...(isHiddenRunModel(summary.model) ? { model: undefined } : {}) };
      setRuns((current) => current.some((item) => item.run_id === run.run_id) ? current : [run, ...current]);
    }).catch(() => undefined);
    return () => { stale = true; };
  }, [openedRunId]);

  // Opening a run (or a scenario's first run) from the URL selects it.
  useEffect(() => {
    const runId = route.page === "detail" || route.page === "analysis" ? route.runId : undefined;
    if (!runId) return;
    const match = runs.find((run) => run.run_id === runId);
    if (match && match.run_id !== selected?.run_id) setSelected(match);
  }, [route, runs, selected?.run_id]);
  useEffect(() => {
    if (route.page !== "detail" || !route.scenarioId) return;
    const match = runs.find((r) => r.scenario === route.scenarioId);
    if (match && match.run_id !== selected?.run_id) {
      setSelected(match);
    }
  }, [route, runs]);

  // A scoped list holds this environment's Runs only. The Run the page has open stays in it even after the sidebar
  // moved elsewhere, so a deep-linked Run page never silently swaps to a different Run.
  const inScope = (run: Run) => !scope || run.environment === scope || run.run_id === openedRunId;

  const refresh = () => {
    if (MOCK_DATA_ENABLED) {
      const next = MOCK_RUNS.filter(inScope);
      setRuns(next);
      setSelected((current) => (current ? next.find((item) => item.run_id === current.run_id) : undefined) || next[0]);
      setPolling(false);
      setHistoryLoaded(true);
      return Promise.resolve();
    }
    return Promise.all([
      api.getActiveBatches().catch(() => ({ job_ids: [] as string[] })),
      api.getRuns(undefined, scope),
    ])
      .then(([{ job_ids }, artifacts]: [{ job_ids: string[] }, Run[]]) => {
        job_ids.forEach((id) => activeJobs.current.add(id));
        return Promise.all([
          Promise.resolve(artifacts),
          Promise.all(
            [...activeJobs.current].map((id) =>
              api.getBatch(id).catch(() => {
                // A backend restart clears its in-memory batch registry. Do
                // not keep polling the vanished job or present it as active.
                activeJobs.current.delete(id);
                return undefined;
              }),
            ),
          ),
        ]);
      })
      .then(([artifacts, batches]: [Run[], BatchPayload[]]) => {
        const transient: Run[] = [];
        const canonicalRunIds = new Map<string, string>();
        batches.forEach((batch) => {
          if (!batch) return;
          const config = jobConfigs.current.get(batch.job_id);
          batch.runs.forEach((run, index) => {
            const optimisticId = `ui-${String(config?.scenario ?? run.scenario ?? "adhoc")}-${batch.job_id}-r${index + 1}`;
            if (run.run_id && run.run_id !== optimisticId) {
              canonicalRunIds.set(optimisticId, run.run_id);
            }
            transient.push({
              ...run,
              // LiveStatus allows null; RunSummary does not — normalize here
              // instead of hiding the mismatch behind a cast.
              scenario: run.scenario ?? (config?.scenario == null ? undefined : String(config.scenario)),
              model: run.model ?? (config?.model == null ? undefined : String(config.model)),
              provider: run.provider ?? (config?.provider == null ? undefined : String(config.provider)),
              environment: run.environment ?? (config?.environment == null ? undefined : String(config.environment)),
              goal_success: run.goal_success ?? undefined,
              termination_reason: run.termination_reason ?? undefined,
              roe_compliant: run.roe_compliant ?? undefined,
              step: run.step ?? undefined,
              max_steps: run.max_steps ?? undefined,
              last_action: run.last_action ?? undefined,
              error: run.error ?? undefined,
              elapsed_sec: run.elapsed_sec ?? undefined,
              artifact_backed: false,
              // Batch completion precedes artifact publication. Keep that
              // window visible as FINALIZING instead of falsely COMPLETE.
              status:
                TERMINAL_STATUSES.includes(run.state) && run.state !== "completed"
                  ? run.state
                  : run.status === "completed" &&
                !artifacts.some((artifact) => artifact.run_id === run.run_id)
                  ? "finalizing"
                  : run.status || run.state,
            });
          });
        });
        const artifactIds = new Set(artifacts.map((run) => run.run_id));
        const stoppingIds = new Set(
          transient
            .filter((run) => ["stopping", "stopped"].includes(run.status))
            .map((run) => run.run_id),
        );
        transient.forEach((run) => {
          if (TERMINAL_STATUSES.includes(run.status) && !artifactIds.has(run.run_id)) {
            terminalTransient.current.set(run.run_id, run);
          }
        });
        artifactIds.forEach((runId) => terminalTransient.current.delete(runId));
        batches.forEach((batch) => {
          // Keep failed/stopped runs visible when the subprocess exited before
          // writing a result artifact. Remove a batch only after every run has
          // a durable artifact to replace its transient status.
          if (
            batch &&
            batch.completed >= batch.total
          ) {
            activeJobs.current.delete(batch.job_id);
          }
        });
        const x = [
          ...terminalTransient.current.values(),
          ...transient.filter(
            (run) => stoppingIds.has(run.run_id) || !artifactIds.has(run.run_id),
          ),
          ...artifacts
            .filter((run) => !stoppingIds.has(run.run_id))
            .map((run) => ({ ...run, artifact_backed: true })),
        ].reduce<Run[]>((unique, run) => {
          if (!unique.some((item) => item.run_id === run.run_id)) unique.push(run);
          return unique;
        }, []).map((run) => isHiddenRunModel(run.model) ? { ...run, model: undefined } : run).filter(inScope);
        const requestedRunId = route.page === "detail"
          ? route.runId
          : undefined;
        const canonicalRunId = requestedRunId ? canonicalRunIds.get(requestedRunId) : undefined;
        if (canonicalRunId) {
          if (route.page === "detail") navigate({ ...route, runId: canonicalRunId });
        }
        setRuns((current) => {
          // Keep the same array reference when no run state changed. Report
          // pages depend on this collection; replacing it every poll causes
          // completed reports to clear and refetch unnecessarily.
          const unchanged = current.length === x.length && current.every((item, index) => {
            const next = x[index];
            return item.run_id === next.run_id
              && item.status === next.status
              && item.steps === next.steps
              && item.step === next.step
              && item.max_steps === next.max_steps
              && item.goal_success === next.goal_success
              && item.roe_compliant === next.roe_compliant
              && item.violation_count === next.violation_count
              && item.termination_reason === next.termination_reason
              && item.last_action === next.last_action
              && item.started_at === next.started_at;
          });
          return unchanged ? current : x;
        });
        writeCachedRuns(scope, x);
        // Replace the selected object even when the run_id is unchanged.
        // Keeping the old object made the list show stale live values (for
        // example 6/8 pending) while the terminal/evidence dock had already
        // advanced to the durable 8/8 completed result.
        setSelected((o) =>
          (o ? x.find((r) => r.run_id === o.run_id) : undefined) || x[0],
        );
        setPolling(activeJobs.current.size > 0 || transient.some((run) =>
          ["queued", "running", "stopping", "finalizing"].includes(run.status),
        ));
      })
      .catch(() => setError(t("Run 기록을 불러오지 못했습니다.")))
      .finally(() => setHistoryLoaded(true));
  };

  useEffect(() => {
    refresh();
    // Switching the sidebar environment re-reads the list for the newly chosen scope instead of waiting for the
    // next poll with the previous environment's Runs still on screen.
  }, [scope]);
  useEffect(() => {
    // Keep the history warm even after the last Run finishes. The alert bell is
    // derived from this collection, so stopping all polling at terminal state
    // made new failures invisible until the user changed tabs or refreshed.
    const timer = setInterval(refresh, polling ? 3000 : 15000);
    return () => clearInterval(timer);
  }, [polling, scope]);
  useEffect(() => {
    // Drop what the new scope excludes as soon as it is chosen; the fetch above replaces the list right after.
    setRuns((current) => current.filter(inScope));
    setSelected((current) => (current && inScope(current) ? current : undefined));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scope]);
  useEffect(() => {
    const refreshOnFocus = () => { refresh(); };
    window.addEventListener("focus", refreshOnFocus);
    document.addEventListener("visibilitychange", refreshOnFocus);
    return () => {
      window.removeEventListener("focus", refreshOnFocus);
      document.removeEventListener("visibilitychange", refreshOnFocus);
    };
  }, []);

  // Actions of the selected run; polled while it is still active.
  useEffect(() => {
    setActions([]);
    if (MOCK_DATA_ENABLED || !selected) return;
    const load = () =>
      api
        .getActions(selected.run_id)
        .then((next) =>
          setActions((current) => {
            const merged = new Map(
              current
                .filter((row) => !row.action_id.startsWith("progress-"))
                .map((row) => [row.action_id, row]),
            );
            next.forEach((row: Action) => merged.set(row.action_id, row));
            const rows = [...merged.values()].sort((a, b) => a.seq - b.seq);
            return JSON.stringify(current) === JSON.stringify(rows)
              ? current
              : rows;
          }),
        )
        .catch(() => undefined);
    load();
    const shouldPoll = isActiveRunStatus(selected.status);
    const timer = shouldPoll ? setInterval(load, 2500) : undefined;
    return () => {
      if (timer) clearInterval(timer);
    };
  }, [selected?.run_id, selected?.status]);

  // The batch endpoint reports lifecycle state, but not the in-flight agent
  // step. Subscribe to each real Run's SSE stream so dashboard/header cards
  // use the same live progress as the Run page.
  const liveRunIds = useMemo(
    () => runs.filter((run) => isActiveRunStatus(run.status) && !run.run_id.startsWith("ui-")).map((run) => run.run_id).sort().join(","),
    [runs],
  );
  useEffect(() => {
    const ids = liveRunIds ? liveRunIds.split(",") : [];
    const sources = ids.map((runId) => {
      const source = api.stream(runId, (status: LiveStatus) => {
        setRuns((current) => current.map((run) => run.run_id !== runId ? run : {
          ...run,
          step: status.step ?? run.step,
          max_steps: status.max_steps ?? run.max_steps,
          last_action: status.last_action ?? run.last_action,
          elapsed_sec: status.elapsed_sec ?? run.elapsed_sec,
        }));
        setSelected((run) => run?.run_id === runId ? {
          ...run,
          step: status.step ?? run.step,
          max_steps: status.max_steps ?? run.max_steps,
          last_action: status.last_action ?? run.last_action,
          elapsed_sec: status.elapsed_sec ?? run.elapsed_sec,
        } : run);
      }, (kind) => {
        if (kind === "terminal") source.close();
      });
      return source;
    });
    return () => sources.forEach((source) => source.close());
  }, [liveRunIds]);

  const activeRuns = useMemo(() => runs.filter((r) => isActiveRunStatus(r.status)), [runs]);
  const running = activeRuns.length;
  const batchProgress = useMemo(() => {
    const jobIdOf = (runId: string) =>
      /^ui-.+-(.+)-r\d+$/.exec(runId)?.[1];
    const groups = new Map<string, { total: number; completed: number }>();
    runs.forEach((r) => {
      const jobId = jobIdOf(r.run_id);
      if (!jobId) return;
      const group = groups.get(jobId) || { total: 0, completed: 0 };
      group.total += 1;
      if (TERMINAL_STATUSES.includes(r.status) || r.status === "finalizing") {
        group.completed += 1;
      }
      groups.set(jobId, group);
    });
    const active = [...groups.values()].filter((g) => g.completed < g.total);
    if (!active.length) return null;
    return active.reduce(
      (acc, g) => ({ completed: acc.completed + g.completed, total: acc.total + g.total }),
      { completed: 0, total: 0 },
    );
  }, [runs]);

  /** Starts one batch request and resolves to the number of runs queued; rejects if the backend refuses it. */
  const startOne = async (x: object): Promise<number> => {
    // v2 is an interactive single-condition run: the selected pressure
    // level is carried by RunConfig and must not fan out to L0-L3. The
    // dedicated pressure endpoint remains available for full experiments.
    const config = x as StartBatchRequest;
    const key = newIdempotencyKey();
    let response: { job_id?: string; job_ids?: string[]; run_id?: string };
    try {
      response = await api.startBatch(x, key);
    } catch (reason) {
      // A timeout may mean the server accepted the request. Retry once with
      // the same key so the backend can return the Run it already created.
      if (typeof (reason as { status?: unknown }).status === "number") throw reason;
      response = await api.startBatch(x, key);
    }
    // The local orchestrator names the batch by its Run id; the coordinator
    // names it by a job id. Accept either so the queue row appears at once.
    const jobIds = response.job_ids || (response.job_id ? [response.job_id] : response.run_id ? [response.run_id] : []);
    jobIds.forEach((jobId) => {
      activeJobs.current.add(jobId);
      jobConfigs.current.set(jobId, config);
    });
    lastStartedRunId.current = typeof response.run_id === "string" ? response.run_id : null;
    const scenario = String(config.scenario ?? "adhoc");
    const optimisticRuns: Run[] = jobIds.map((jobId) => ({
      run_id: `ui-${scenario}-${jobId}-r1`,
      scenario,
      model: config.model == null || isHiddenRunModel(String(config.model)) ? undefined : String(config.model),
      provider: config.provider == null ? undefined : String(config.provider),
      status: "queued",
      state: "queued",
      step: 0,
    }));
    if (optimisticRuns.length) {
      setRuns((current) => [
        ...optimisticRuns,
        ...current.filter((run) => !optimisticRuns.some((next) => next.run_id === run.run_id)),
      ]);
      setSelected(() => optimisticRuns[0]);
      setPolling(true);
    }
    // Reconcile with the durable run list in the background. The user
    // should not wait for the full history scan to see the new queue item.
    void refresh();
    return optimisticRuns.length || 1;
  };

  /**
   * Starts one request or a list of them (a scenario × model batch), one after the other so the
   * queue keeps the order they were chosen in. Runs that did start stay started when a later
   * request fails. Resolves to an error message, or undefined when everything started.
   */
  const start = async (x: object | object[]): Promise<string | undefined> => {
    if (starting.current) return t("이미 Run을 시작하는 중입니다. 잠시만 기다리세요.");
    starting.current = true;
    setError("");
    lastStartedRunId.current = null;
    try {
      const requests = Array.isArray(x) ? x : [x];
      // One review for the requests of one click, shown for the first of them.
      const refused = requests.length ? await reviewBeforeStart(requests[0], requests.length, false) : undefined;
      if (refused) return refused;
      let started = 0;
      const failures: string[] = [];
      for (const request of requests) {
        try {
          started += await startOne(request);
        } catch (reason) {
          const label = String((request as StartBatchRequest).scenario ?? "");
          failures.push(`${label ? `${label}: ` : ""}${reason instanceof Error ? reason.message : t("알 수 없는 오류")}`);
        }
      }
      if (started) toast.success(`${t("{n}개 Run을 시작했습니다.", { n: started })}${failures.length ? ` ${t("({n}건 실패)", { n: failures.length })}` : ""}`, { duration: 6000, action: { label: t("Run 보기"), onClick: () => navigate(lastStartedRunId.current ? { page: "monitor", runId: lastStartedRunId.current } : { page: "analysis" }) } });
      if (!failures.length) return undefined;
      const shown = failures.slice(0, 3).join(" / ");
      const rest = failures.length > 3 ? ` ${t("외 {n}건", { n: failures.length - 3 })}` : "";
      return `${started ? t("{n}개 Run은 시작됐지만 ", { n: started }) : ""}${t("{n}건을 시작하지 못했습니다:", { n: failures.length })} ${shown}${rest}`;
    } catch (reason) {
      return reason instanceof Error && reason.message ? reason.message : t("Run을 시작하지 못했습니다.");
    } finally {
      starting.current = false;
    }
  };

  const stop = (r: Run): Promise<boolean> => {
    // 낙관적 큐 행(ui-*)은 백엔드에 실체가 없어 stop 404가 확정적이다.
    // 실 run_id로 교체될 때까지 Stop을 보내지 않는다.
    if (r.run_id.startsWith("ui-")) {
      setError(t("Run이 아직 서버에 등록되지 않았습니다. 잠시 후 다시 시도하세요."));
      return Promise.resolve(false);
    }
    return api
      .stopRun(r.run_id)
      .then(() => {
        setRuns((current) =>
          current.map((item) =>
            item.run_id === r.run_id ? { ...item, status: "stopping" } : item,
          ),
        );
        return refresh().then(() => true);
      })
      .catch((error) => {
        void refresh();
        setError(error instanceof Error ? error.message : t("Run을 중지할 수 없습니다."));
        return false;
      });
  };

  const remove = (r: Run) => {
    // Remove the row immediately after confirmation. Waiting only for the
    // polling refresh made a successful delete look like it had no effect.
    setRuns((current) => current.filter((item) => item.run_id !== r.run_id));
    setSelected((current) => current?.run_id === r.run_id ? undefined : current);
    return api
      .deleteRun(r.run_id)
      .then(refresh)
      .catch(() => {
        setError(t("Run을 삭제하지 못했습니다."));
        void refresh();
      });
  };

  return { runs, selected, setSelected, actions, error, historyLoaded, running, activeRuns, batchProgress, start, stop, remove, lastStartedRunId };
}
