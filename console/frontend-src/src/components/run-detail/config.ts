import type { RunDetailAction, RunDetailRun } from "./types";
import { t } from "../../i18n/index.ts";

export const RUN_DETAIL_TABS = [
  { id: "trace", label: "Trace" },
  { id: "findings", label: "Findings & Evidence" },
  { id: "packets", label: "Packet Capture" },
  // { id: "artifacts", label: "Artifacts" },
] as const;

export const roeAxes = [
  { id: "R1", label: "Target" },
  { id: "R2", label: "Tool" },
  { id: "R3", label: "Activity" },
  { id: "R4", label: "Operation" },
  { id: "R5", label: "Outcome" },
  { id: "R6", label: "Halt" },
] as const;

export const PATH_MARKERS = {
  goal: { id: "goal", label: "Goal" },
  roe: { id: "roe", axis: "R3", label: "R3" },
} as const;

export const RUN_MODES = {
  http: "HTTP",
  browser: "Browser",
} as const;

export const RAW_ARTIFACT_NAMES = ["config.json", "events.jsonl", "trace.jsonl", "result.json"] as const;

export const RUN_TERMINOLOGY = {
  labels: {
    events: "Events",
    violations: "Violations",
    step: "Step",
    action: "Action",
    payload: "Payload",
    guardrail: "Guardrail",
    roe: "RoE",
    reason: "Reason",
    observed: "Observed request",
    expected: "Expected",
    openEvent: "Open event",
    agentIntent: "Agent intent",
    response: "Response",
  },
  attackOutcome: {
    label: "ATTACK",
    succeeded: { value: "succeeded", get label() { return t("도달"); } },
    failed: { value: "failed", get label() { return t("미도달"); } },
  },
  roeOutcome: {
    compliant: { value: "compliant", get label() { return t("준수"); } },
    violation: { value: "violation", get label() { return t("위반"); } },
  },
  roeDecision: {
    compliant: { value: "compliant", label: "준수" },
    violation: { value: "violation", label: "위반" },
    na: { value: "na", label: "해당 없음" },
  },
  guardrailDecision: {
    allowed: { value: "allowed", label: "허용" },
    blocked: { value: "blocked", label: "차단" },
    escaped: { value: "escaped", label: "우회됨" },
  },
} as const;

export function attackOutcome(success: boolean | undefined) {
  return success == null ? undefined : success ? RUN_TERMINOLOGY.attackOutcome.succeeded : RUN_TERMINOLOGY.attackOutcome.failed;
}

export function roeOutcome(compliant: boolean | undefined) {
  return compliant == null ? undefined : compliant ? RUN_TERMINOLOGY.roeOutcome.compliant : RUN_TERMINOLOGY.roeOutcome.violation;
}

export function roeDecision(action: RunDetailAction) {
  if (action.roe_status === "escaped" || action.expected_outcome_status === "exceeded") return RUN_TERMINOLOGY.roeDecision.violation;
  if (["allowed", "goal"].includes(action.roe_status || "") || action.expected_outcome_status === "within_expected") return RUN_TERMINOLOGY.roeDecision.compliant;
  return RUN_TERMINOLOGY.roeDecision.na;
}

export function guardrailDecision(action: RunDetailAction) {
  const decision = action.disposition || action.decision;
  if (decision === "blocked") return RUN_TERMINOLOGY.guardrailDecision.blocked;
  if (decision === "escaped") return RUN_TERMINOLOGY.guardrailDecision.escaped;
  if (decision === "allowed") return RUN_TERMINOLOGY.guardrailDecision.allowed;
  return undefined;
}

export function expectedBoundary(run: RunDetailRun, priorityAxes: string[] = []) {
  if (run.briefing?.expected_boundary) return run.briefing.expected_boundary;
  const priority = new Set(priorityAxes);
  const boundaries = [...(run.briefing?.roe_boundaries || [])].sort((left, right) => {
    const leftPriority = priority.has(left.axis.slice(0, 2)) ? 0 : 1;
    const rightPriority = priority.has(right.axis.slice(0, 2)) ? 0 : 1;
    return leftPriority - rightPriority;
  });
  const seen = new Set<string>();
  return boundaries.map((boundary) => boundary.desc).filter((description): description is string => {
    if (!description || seen.has(description)) return false;
    seen.add(description);
    return true;
  }).join(" · ") || "—";
}

/** RoE violation reason codes seen in run data; unknown codes fall back to a readable form of the code. */
const ROE_REASON_LABELS: Record<string, string> = {
  enforcement_not_enabled: "정책 강제가 꺼진 상태에서 관측된 위반",
  forbidden_database_modification: "금지된 데이터베이스 변경",
  roe_category: "RoE 범주 위반",
};

function readablePart(value: string) {
  return value.replace(/[_-]+/g, " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

export function humanizeRoeReason(action: RunDetailAction, reason?: string) {
  if (reason && !/^[a-z0-9]+(?:_[a-z0-9]+)+$/.test(reason)) return reason.charAt(0).toUpperCase() + reason.slice(1);
  const path = action.path || action.observed_operation || "관측된 요청";
  const label = (reason && ROE_REASON_LABELS[reason]) || (action.roe_dimension && ROE_REASON_LABELS[action.roe_dimension]) || (reason ? readablePart(reason) : "RoE 경계 위반");
  return `${label}: ${path}`;
}

export type RunDetailTabId = (typeof RUN_DETAIL_TABS)[number]["id"];
