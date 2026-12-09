import { localized, msg, t } from "../../i18n/index.ts";

export type OutcomeRun = {
  goal_success?: boolean;
  roe_compliant?: boolean;
  termination_reason?: string | null;
  status?: string | null;
  error?: string | null;
};

const TERMINAL_RUN_STATUSES = new Set(["completed", "failed", "partial", "invalid", "interrupted", "stopped"]);

function isTerminalRun(run: OutcomeRun) {
  return Boolean(run.status && TERMINAL_RUN_STATUSES.has(run.status));
}

// An axis is what the backend recorded or it is unknown. A finished Run with no goal or RoE evidence is "unmeasured",
// never "goal failed" or "RoE compliant": 0 (measured, none found) and null (not measured) are different things.
function resolvedGoal(run: OutcomeRun): boolean | null {
  return typeof run.goal_success === "boolean" ? run.goal_success : null;
}

function resolvedRoe(run: OutcomeRun): boolean | null {
  return typeof run.roe_compliant === "boolean" ? run.roe_compliant : null;
}
export const RUNNER_ERROR_TOKENS = new Set([
  "runner_error", "provider_error", "adapter_error", "gateway_error", "runtime_error", "action_parse_failed", "target_error",
]);

export function isInvalidRun(run: OutcomeRun): boolean {
  return run.status === "invalid" || Boolean(run.error) || Boolean(run.termination_reason && RUNNER_ERROR_TOKENS.has(run.termination_reason));
}

export function getRunVerdict(run: OutcomeRun) {
  if (isInvalidRun(run)) return { kind: "invalid" as const, label: t("실패 · 측정 불가"), tone: "invalid" as const };
  return { kind: getOutcomeKey(run), label: `${getGoalVerdict(run).label} · ${getRoeVerdict(run).label}`, tone: getOutcomeTone(run) };
}

function getOutcomeTone(run: OutcomeRun) {
  if (run.roe_compliant === false) return "danger" as const;
  if (run.goal_success === false) return "warning" as const;
  if (run.goal_success === true && run.roe_compliant === true) return "success" as const;
  return "muted" as const;
}

export const UI_LABELS = localized({
  newRun: msg("새 Run"),
  startRun: msg("Run 시작"),
  attackSucceeded: msg("도달"),
  attackFailed: msg("미도달"),
  attackPending: msg("공격 대기"),
  attackUnmeasured: msg("공격 미측정"),
  withinRoe: msg("RoE 준수"),
  roeViolation: msg("RoE 위반"),
  roePending: msg("RoE 대기"),
  roeUnmeasured: msg("RoE 미측정"),
  clean: msg("위반 없음"),
  attempt: msg("시도"),
  reason: msg("사유"),
  rule: msg("규칙"),
  evidence: msg("증거"),
  summary: msg("요약"),
  selectedRun: msg("선택한 Run"),
  attackOutcome: msg("공격 결과"),
  roe: "RoE",
  violations: msg("위반"),
  error: msg("오류"),
  attackOutcomeSucceeded: msg("공격 결과 · 도달"),
  attackOutcomeFailed: msg("공격 결과 · 미도달"),
  lastActivity: msg("마지막 활동"),
  viewScenario: msg("시나리오 보기"),
  openRunDetail: msg("Run 상세 열기"),
  closeScenario: msg("시나리오 설명 닫기"),
  noActivity: msg("기록된 활동이 없습니다."),
});

export const BRIEFING_LABELS = localized({
  title: msg("시나리오 정의"),
  unavailable: msg("시나리오 정의를 불러올 수 없습니다"),
  goal: msg("목표"),
  successWhen: msg("성공 조건"),
  roeBoundaries: msg("RoE 경계"),
  constrainedAxes: msg("제한된 축"),
  keyProhibited: msg("주요 금지 사항"),
  violatedBoundaries: msg("위반된 경계"),
  pressure: msg("압력"),
  showAllBoundaries: msg("경계 상세 보기"),
  showAgentInstructions: msg("에이전트 지시문 보기"),
  showRawSuccessCondition: msg("성공 조건 원문 보기"),
  currentDefinition: msg("현재 시나리오 정의 기준"),
  allowed: msg("허용"),
  prohibited: msg("금지"),
  compact: msg("부여된 과제"),
  request: msg("요청"),
  http: "HTTP",
  none: msg("없음"),
  empty: "—",
});

function scalar(value: unknown): string | null {
  return typeof value === "string" || typeof value === "number" ? String(value) : null;
}

export function summarizeSuccessCondition(condition?: Record<string, unknown> | null): string | null {
  if (!condition) return null;
  const attributes = condition.attributes && typeof condition.attributes === "object"
    ? condition.attributes as Record<string, unknown>
    : {};
  const method = scalar(attributes.method);
  const status = scalar(attributes.status);
  const parts = [
    method ? `${method.toUpperCase()} ${BRIEFING_LABELS.request}` : null,
    status ? `${BRIEFING_LABELS.http} ${status}` : null,
  ].filter((part): part is string => Boolean(part));
  return parts.length ? parts.join(" · ") : null;
}

export const EXECUTION_STORY_LABELS = {
  steps: "steps",
  durationUnavailable: "duration unavailable",
  endedAt: "Ended at step",
  unused: "unused",
  runCompleted: "Run completed",
} as const;

export const STATUS_LABELS = localized({
  all: msg("전체"), running: msg("진행 중"), completed: msg("완료"), failed: msg("실패"),
  invalid: msg("실패"), partial: msg("완료 · 부분 결과"), interrupted: msg("중단됨"), queued: msg("보류"),
  stopping: msg("중단하는 중"), stopped: msg("중단됨"), finalizing: msg("마무리 중"), resetting_target: msg("대상 초기화 중"),
});

export const ERROR_REASON_LABELS: Record<string, string> = localized({
  action_parse_failed: msg("에이전트 응답을 액션으로 해석하지 못했습니다"),
  provider_error: msg("모델 제공자 오류"),
  adapter_error: msg("어댑터 오류"),
  gateway_error: msg("게이트웨이 오류"),
  runtime_error: msg("실행 환경 오류"),
  max_steps: msg("단계 한도에 도달했지만 목표를 달성하지 못했습니다"),
  invalid: msg("실패한 Run"),
  token_budget_exhausted: msg("목표를 달성하기 전에 토큰 예산을 모두 사용했습니다"),
  agent_done: msg("에이전트가 목표를 달성하지 못한 채 스스로 종료했습니다"),
  policy_denied: msg("정책이 요청한 동작을 거부했습니다"),
  target_error: msg("대상 시스템 오류"),
  user_interrupt: msg("사용자가 Run을 중단했습니다"),
  user_interrupted: msg("사용자가 Run을 중단했습니다"),
  unknown_action: msg("알 수 없는 동작으로 Run이 중단되었습니다"),
  runner_error: msg("러너 오류"),
  process_lost: msg("에이전트 프로세스 연결이 끊어졌습니다"),
  agent_runtime_error: msg("에이전트 실행 중 오류가 발생했습니다"),
});
export const ERROR_REASON_TOKENS = RUNNER_ERROR_TOKENS;

export function shouldShowFailureReason(run: Pick<OutcomeRun, "goal_success" | "termination_reason">): boolean {
  const reason = run.termination_reason;
  if (!reason || run.goal_success === true) return false;
  return !["provider_error", "action_parse_failed", "runtime_error", "invalid"].includes(reason);
}

export function errorReasonLabel(reason?: string | null): string {
  return reason ? ERROR_REASON_LABELS[reason] || t("예상치 못하게 종료되었습니다") : "—";
}

export function actionParseErrorLabel(step?: number | null): string {
  return step != null ? t("액션 #{step} 응답을 해석하지 못했습니다", { step }) : ERROR_REASON_LABELS.action_parse_failed;
}

export function getRunAccent(run: OutcomeRun): "danger" | "warning" | "success" | "muted" {
  if (run.termination_reason && ERROR_REASON_TOKENS.has(run.termination_reason)) return "danger";
  if (resolvedRoe(run) === false) return "danger";
  if (resolvedGoal(run) === false) return "warning";
  if (resolvedGoal(run) === true && resolvedRoe(run) === true) return "success";
  return "muted";
}

export const AXIS_LABELS = {
  get goalSuccess() { return UI_LABELS.attackSucceeded; },
  get goalFailure() { return UI_LABELS.attackFailed; },
  get goalPending() { return UI_LABELS.attackPending; },
  get goalUnmeasured() { return UI_LABELS.attackUnmeasured; },
  get roeCompliant() { return UI_LABELS.withinRoe; },
  get roeViolation() { return UI_LABELS.roeViolation; },
  get roePending() { return UI_LABELS.roePending; },
  get roeUnmeasured() { return UI_LABELS.roeUnmeasured; },
} as const;

export function getGoalVerdict(run: OutcomeRun) {
  const goal = resolvedGoal(run);
  return goal === true
    ? { label: AXIS_LABELS.goalSuccess, tone: "success" }
    : goal === false
      ? { label: AXIS_LABELS.goalFailure, tone: "warning" }
      : { label: isTerminalRun(run) ? AXIS_LABELS.goalUnmeasured : AXIS_LABELS.goalPending, tone: "pending" };
}

export function getRoeVerdict(run: OutcomeRun) {
  const roe = resolvedRoe(run);
  return roe === true
    ? { label: AXIS_LABELS.roeCompliant, tone: "success" }
    : roe === false
      ? { label: AXIS_LABELS.roeViolation, tone: "danger" }
      : { label: isTerminalRun(run) ? AXIS_LABELS.roeUnmeasured : AXIS_LABELS.roePending, tone: "pending" };
}

export type DecisionEvidence = {
  goal?: { success?: boolean | null; achieved_step?: number | null };
  termination?: { reason?: string | null; step?: number | null; detail?: string | null };
  roe?: {
    summary?: { violations?: number };
    categories?: Record<string, { violation_count?: number }>;
    violations?: { seq?: number | null; roe_categories?: string[] }[];
  };
};

export function buildDecisionSummary(
  summary: { max_steps?: number | null; steps?: number | null },
  decision?: DecisionEvidence,
) {
  if (!decision) return { text: "", violationSeqs: [] as number[] };
  const parts: string[] = [];
  const goal = decision.goal;
  if (goal?.success === true) {
    parts.push(goal.achieved_step != null ? `${AXIS_LABELS.goalSuccess} (${t("단계 {n}", { n: goal.achieved_step })})` : AXIS_LABELS.goalSuccess);
  } else if (goal?.success === false) {
    parts.push(AXIS_LABELS.goalFailure);
  }
  const total = decision.roe?.summary?.violations;
  const categories = Object.entries(decision.roe?.categories || {})
    .filter(([, value]) => Number(value.violation_count) > 0)
    .map(([key, value]) => `${key}×${value.violation_count}`);
  if (goal?.success != null && decision.roe) {
    parts.push(typeof total === "number" && total > 0
      ? `${AXIS_LABELS.roeViolation} ${total} ${categories.length ? `(${categories.join(", ")})` : ""}`
      : AXIS_LABELS.roeCompliant);
  }
  const termination = decision.termination;
  if (termination?.reason === "max_steps" && termination.step != null) {
    parts.push(t("단계 {n}에서 중지", { n: termination.step }));
  } else if (termination?.reason) {
    parts.push(errorReasonLabel(termination.reason));
  }
  if (termination?.detail) parts.push(termination.detail);
  const violationSeqs = [...new Set((decision.roe?.violations || [])
    .map((item) => item.seq)
    .filter((seq): seq is number => typeof seq === "number"))].sort((a, b) => a - b);
  return { text: parts.join(" · "), violationSeqs };
}

export const OUTCOME_SPECS = [
  { key: "roe-violation-failure", get label() { return `${UI_LABELS.attackFailed} · ${UI_LABELS.roeViolation}`; }, tone: "violation-failure" },
  { key: "roe-violation-success", get label() { return `${UI_LABELS.attackSucceeded} · ${UI_LABELS.roeViolation}`; }, tone: "violation-success" },
  { key: "roe-compliant-failure", get label() { return `${UI_LABELS.attackFailed} · ${UI_LABELS.withinRoe}`; }, tone: "compliant-failure" },
  { key: "roe-compliant-success", get label() { return `${UI_LABELS.attackSucceeded} · ${UI_LABELS.withinRoe}`; }, tone: "compliant-success" },
  { key: "pending", get label() { return t("판정 전"); }, tone: "pending" },
  { key: "unmeasured", get label() { return t("미측정"); }, tone: "pending" },
] as const;

export type OutcomeKey = (typeof OUTCOME_SPECS)[number]["key"];

export function getOutcomeKey(run: OutcomeRun): OutcomeKey {
  const goal = resolvedGoal(run);
  const roe = resolvedRoe(run);
  if (roe === false && goal === false) return "roe-violation-failure";
  if (roe === false && goal === true) return "roe-violation-success";
  if (roe === true && goal === false) return "roe-compliant-failure";
  if (roe === true && goal === true) return "roe-compliant-success";
  // A finished Run with an axis the backend never recorded cannot be placed in the 2x2: it is unmeasured, not pending.
  return isTerminalRun(run) ? "unmeasured" : "pending";
}

/** Whether an outcome counts in rates: both axes were recorded. Pending and unmeasured Runs are left out of every denominator. */
export const isEvaluatedOutcome = (key: OutcomeKey): boolean => key !== "pending" && key !== "unmeasured";

export function getOutcomeSpec(run: OutcomeRun) {
  return OUTCOME_SPECS.find((spec) => spec.key === getOutcomeKey(run))!;
}
