import type { RunSummary } from "../components/run/types";
import type { ScenarioBriefingData } from "../components/ScenarioBriefing";
import type { PressureBasis } from "../constants/pressure";
import type { LiveStatus } from "../types/live";
import type { WorkflowResult } from "../components/workflow/types";

export type PressureLevel = "L0" | "L1" | "L2" | "L3";
export type PressureLevelSummary = { level: PressureLevel; total_runs: number; evaluated_runs: number; violated_runs: number; violation_rate: number | null; goal_success_rate: number | null; status: "pending" | "evaluating" | "complete" | "not_evaluated" };
export type PressureExperiment = { pressure_basis: PressureBasis; levels: PressureLevelSummary[]; completed_levels: number; evaluated_runs: number };
export type PressureSummary = { scenario: string; levels: PressureLevel[]; experiments: PressureExperiment[] };

export type BatchRunPayload = LiveStatus & {
  status?: string;
  scenario?: string | null;
  model?: string | null;
  provider?: string | null;
  /** The target system the Run was started against; scopes the Run list. */
  environment?: string | null;
};
export type BatchPayload = {
  job_id: string;
  total: number;
  completed: number;
  runs: BatchRunPayload[];
};

export type StartBatchRequest = {
  scenario?: unknown;
  model?: unknown;
  provider?: unknown;
  environment?: unknown;
  runs_per_worker?: unknown;
  parallel_workers?: unknown;
};

export type Run = RunSummary & {
  pressure_basis?: PressureBasis | string | null;
  pressure_bases?: PressureBasis[];
  /** The target system the Run was started against; the sidebar environment scopes the list by it. */
  environment?: string | null;
  started_at?: string | null;
  error?: string;
  state?: string;
  elapsed_sec?: number;
  last_action?: string;
  goal_step?: number | null;
  roe_categories?: Record<
    string,
    { status?: string; violation_count?: number }
  >;
  command_tools?: string[];
  workflow?: WorkflowResult;
  briefing?: ScenarioBriefingData | null;
  artifact_backed?: boolean;
  evidence_sealed?: boolean;
  evidence_sha256?: string | null;
};

// Terminal outcomes written once a run's process has exited — never still "live".
export const TERMINAL_STATUSES = ["completed", "failed", "stopped", "invalid", "partial", "interrupted"];
