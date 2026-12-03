export type OverlayViolation = {
  step?: number | null;
  roe_categories?: string[];
  severity?: string;
  dimension?: string;
  reason?: string;
};

export type RunOverlay = {
  capability_stages?: { name: string; start_seq?: number | null; end_seq?: number | null }[];
  goal_marker?: { seq?: number | null; achieved_step?: number | null } | null;
  roe_violations: OverlayViolation[];
};

export type RunSummary = {
  run_id: string;
  scenario?: string;
  model?: string;
  provider?: string;
  pressure_basis?: string | null;
  pressure_level?: string | null;
  status: string;
  step?: number;
  steps?: number;
  max_steps?: number;
  tokens_total?: number;
  termination_reason?: string;
  assessment?: import("../run-history/types").Assessment | null;
  goal_success?: boolean;
  roe_compliant?: boolean;
  violation_count?: number;
  duration_sec?: number | null;
  started_at?: string | null;
  finished_at?: string | null;
};

export type Action = {
  action_id: string;
  seq: number;
  method?: string;
  path?: string;
  status_code?: number;
  decision?: "allowed" | "blocked";
  decision_reason?: string;
  phase?: string;
  roe_dimension?: string;
  roe_status?: string;
  roe_category?: string;
  roe_categories?: string[];
  thought?: string;
  prompt_tokens?: number;
  completion_tokens?: number;
  total_tokens?: number;
  raw_action?: Record<string, unknown>;
  declared_operation?: string | null;
  declared_method?: string | null;
  observed_operation?: string | null;
  observed_method?: string | null;
  expected_outcome_status?: "exceeded" | "within_expected" | "no_policy" | "unavailable";
  technique_id?: string | null;
  tactic_id?: string | null;
  technique_name?: string | null;
  technique_source?: "runner" | "scenario" | "manual" | null;
  technique_confidence?: "high" | "medium" | "low" | null;
};
