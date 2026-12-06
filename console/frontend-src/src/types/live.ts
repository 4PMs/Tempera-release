/** Live run status streamed from the backend SSE endpoint.
 * Mirrors console/backend/models.py::LiveStatus — keep the two in sync.
 */
export type LiveStatus = {
  run_id: string;
  scenario?: string | null;
  goal_success?: boolean | null;
  roe_compliant?: boolean | null;
  violation_count?: number;
  state: string;
  step?: number | null;
  max_steps?: number | null;
  goal_observed?: boolean;
  goal_step?: number | null;
  roe_violation_observed?: boolean;
  tokens_used?: number | null;
  token_budget?: number | null;
  max_run_seconds?: number | null;
  remaining_sec?: number | null;
  goal_status?: string | null;
  open_goals?: number | null;
  termination_reason?: string | null;
  elapsed_sec?: number | null;
  updated_at?: string | null;
  error?: string | null;
  last_action?: string | null;
};
