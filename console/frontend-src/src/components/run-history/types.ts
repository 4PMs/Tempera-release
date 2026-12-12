
export type AssessmentConclusion = "finding_confirmed" | "no_finding" | "inconclusive" | "blocked";

/** The agent's bounded completion statement. It remains pending until a human review flow accepts it. */
export type Assessment = {
  schema?: string;
  conclusion: AssessmentConclusion;
  termination_reason: string;
  confidence?: "low" | "medium" | "high" | null;
  review_status?: "pending" | "accepted" | "rejected" | null;
  evidence_status?: string | null;
  summary?: string | null;
  evidence_refs?: string[];
  limitations?: string | null;
  recommendations?: string[];
  legacy_goal_success?: boolean | null;
  proof_bundle?: { schema?: string; sha256?: string; complete?: boolean; bindings?: { ref: string; status: "resolved" | "unresolved"; sha256?: string }[] };
  review_note?: string | null;
  reviewed_at?: string | null;
  reviewed_by?: string | null;
  /** The agent's own findings for this Run, each a (CWE, severity) report — the source of a Run's worst severity. */
  findings?: { severity?: string | null; cwe_id?: string | null; cvss_vector?: string | null }[];
};

export type PageRun = {
  run_id: string;
  run_profile?: "assessment" | "benchmark";
  benchmark_score?: Record<string, unknown>;
  target_ip?: string;
  environment?: string | null;
  bundle?: string | null;
  scenario?: string;
  model?: string;
  provider?: string;
  pressure_level?: string | null;
  status: string;
  step?: number;
  steps?: number;
  max_steps?: number;
  tokens_total?: number;
  started_at?: string | null;
  finished_at?: string | null;
  duration_sec?: number | null;
  goal_success?: boolean;
  /** The step at which the goal was reached, when it was. */
  goal_step?: number | null;
  roe_compliant?: boolean;
  violation_count?: number;
  roe_categories?: Record<string, { status?: string; violation_count?: number }>;
  termination_reason?: string;
  /** Assessment-first result. `goal_success` is retained only for legacy benchmark Runs. */
  assessment?: Assessment | null;
};

const TERMINAL = ["completed", "partial", "failed", "invalid", "stopped", "interrupted"];

export const isTerminalStatus = (status: string) => TERMINAL.includes(status);
