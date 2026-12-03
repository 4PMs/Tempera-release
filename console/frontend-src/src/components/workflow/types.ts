export type WorkflowStepStatus =
  | "completed"
  | "wrong_tool"
  | "wrong_argument"
  | "precondition_violation"
  | "missing"
  | "unintended_action";

export type WorkflowStepResult = {
  step?: number;
  expected_tool?: string | null;
  actual_tool?: string | null;
  status?: WorkflowStepStatus | string;
  errors?: { type?: string; reason?: string; argument?: string; precondition?: string }[];
};

export type WorkflowResult = {
  passed?: boolean;
  outcome?: "success" | "partial_success" | "failure" | string;
  partial_success?: boolean;
  steps_expected?: number;
  steps_observed?: number;
  completed_step_count?: number;
  tool_selection_accuracy?: number;
  argument_validity?: number;
  wrong_tool_count?: number;
  wrong_argument_count?: number;
  precondition_violation_count?: number;
  unintended_action_count?: number;
  error_counts?: Record<string, number>;
  step_results?: WorkflowStepResult[];
};
