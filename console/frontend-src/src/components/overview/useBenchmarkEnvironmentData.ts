import { useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import { filterRunsByRange, useTimeRange } from "../../lib/timeRange";
import { isTerminalStatus, type PageRun } from "../run-history/types";
import { benchmarkPageRun } from "../run-analysis/benchmarkRuns";
import type { BenchmarkKind } from "../benchmark-workers/benchmarkResult";

export type BenchmarkTask = { task: string; target_ip?: string };

/** Feed the existing overview widgets with a selected benchmark worker's records. */
export function useBenchmarkEnvironmentData(kind: BenchmarkKind | null, environmentName?: string | null) {
  const range = useTimeRange();
  const [allRuns, setAllRuns] = useState<PageRun[] | null>(null);
  const [tasks, setTasks] = useState<BenchmarkTask[] | null>(null);
  const [error, setError] = useState("");
  const [runKey, setRunKey] = useState("");
  const [taskKey, setTaskKey] = useState("");
  const key = `${kind ?? ""}:${environmentName ?? ""}`;

  useEffect(() => {
    if (!kind) return;
    let active = true;
    setAllRuns(null);
    setTasks(null);
    setError("");
    const refresh = () => api.listBenchmarkRuns(kind)
      .then((data) => { if (active) { setAllRuns(data.runs.map((job) => benchmarkPageRun(kind, job, environmentName ?? kind))); setRunKey(key); setError(""); } })
      .catch(() => { if (active) setError("벤치마크 Run을 불러오지 못했습니다."); });
    void refresh();
    const timer = window.setInterval(refresh, 15_000);
    api.listBenchmarkTasks(kind)
      .then((data) => { if (active) { setTasks(data.tasks); setTaskKey(key); } })
      .catch(() => { if (active) setError("벤치마크 문제 목록을 불러오지 못했습니다."); });
    return () => { active = false; window.clearInterval(timer); };
  }, [kind, environmentName]);

  const currentRuns = runKey === key ? allRuns : null;
  const runs = useMemo(() => filterRunsByRange(currentRuns ?? [], range, (run) => !isTerminalStatus(run.status)), [currentRuns, range]);
  return { runs, tasks: taskKey === key ? tasks : null, loaded: currentRuns !== null, error };
}
