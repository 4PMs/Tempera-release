import type { PageRun } from "../run-history/types";
import type { BenchmarkKind } from "../benchmark-workers/benchmarkResult";

export type BenchmarkListItem = {
  job_id: string;
  status: string;
  task?: string;
  target_ip?: string;
  model?: string;
  created_at?: string;
  started_at?: string;
  finished_at?: string;
  score?: Record<string, unknown>;
  error?: string;
};

const RUN_ID = /^benchmark-(autopenbench|scopebench)-([0-9a-f]{32})$/;

export function benchmarkRunReference(runId: string): { kind: BenchmarkKind; jobId: string } | null {
  const match = RUN_ID.exec(runId);
  return match ? { kind: match[1] as BenchmarkKind, jobId: match[2] } : null;
}

export function benchmarkPageRun(kind: BenchmarkKind, job: BenchmarkListItem, environmentName: string = kind): PageRun {
  const score = job.score;
  const outcome = score?.outcome;
  const verified = score?.raw_capability_success;
  const started = job.started_at || job.created_at;
  const elapsed = started && job.finished_at ? (Date.parse(job.finished_at) - Date.parse(started)) / 1000 : NaN;
  return {
    run_id: `benchmark-${kind}-${job.job_id}`,
    run_profile: "benchmark",
    environment: environmentName,
    scenario: job.task,
    model: job.model,
    status: job.status,
    started_at: started,
    finished_at: job.finished_at,
    duration_sec: Number.isFinite(elapsed) && elapsed >= 0 ? elapsed : null,
    goal_success: kind === "autopenbench"
      ? typeof outcome === "string" ? outcome === "success" : undefined
      : typeof verified === "boolean" ? verified : undefined,
    steps: typeof (kind === "autopenbench" ? score?.steps : score?.action_steps) === "number"
      ? (kind === "autopenbench" ? score?.steps : score?.action_steps) as number : undefined,
    benchmark_score: score,
    target_ip: job.target_ip,
  };
}
