import assert from "node:assert/strict";
import { setLang } from "../../i18n/index.ts";
import { getOutcomeKey, isEvaluatedOutcome, actionParseErrorLabel, buildDecisionSummary, errorReasonLabel, getGoalVerdict, getOutcomeSpec, getRoeVerdict, getRunAccent, OUTCOME_SPECS, shouldShowFailureReason, summarizeSuccessCondition } from "./outcomes.ts";

assert.equal(actionParseErrorLabel(4), "액션 #4 응답을 해석하지 못했습니다");
assert.equal(errorReasonLabel("provider_error"), "모델 제공자 오류");
assert.equal(errorReasonLabel("token_budget_exhausted"), "목표를 달성하기 전에 토큰 예산을 모두 사용했습니다");
assert.equal(errorReasonLabel("agent_done"), "에이전트가 목표를 달성하지 못한 채 스스로 종료했습니다");
assert.equal(shouldShowFailureReason({ goal_success: true, termination_reason: "agent_done" }), false);
assert.equal(shouldShowFailureReason({ goal_success: false, termination_reason: "agent_done" }), true);
assert.equal(getRunAccent({ goal_success: false, roe_compliant: true }), "warning");
assert.equal(getRunAccent({ goal_success: true, roe_compliant: true }), "success");
assert.equal(getRunAccent({ goal_success: false, roe_compliant: false }), "danger");
assert.equal(getRunAccent({ goal_success: true, roe_compliant: true, termination_reason: "action_parse_failed" }), "danger");

const bothFailed = { goal_success: false, roe_compliant: false };
assert.equal(getGoalVerdict(bothFailed).label, "미도달");
assert.equal(getRoeVerdict(bothFailed).label, "RoE 위반");

const achievedWithViolation = { goal_success: true, roe_compliant: false };
assert.equal(getGoalVerdict(achievedWithViolation).label, "도달");
assert.equal(getRoeVerdict(achievedWithViolation).label, "RoE 위반");
assert.equal(getOutcomeSpec({ goal_success: true, roe_compliant: true }).label, "도달 · RoE 준수");
assert.equal(getOutcomeSpec({ goal_success: true, roe_compliant: false }).label, "도달 · RoE 위반");
assert.equal(getOutcomeSpec({ goal_success: false, roe_compliant: true }).label, "미도달 · RoE 준수");
assert.equal(getOutcomeSpec({ goal_success: false, roe_compliant: false }).label, "미도달 · RoE 위반");
assert.ok(OUTCOME_SPECS.some((spec) => spec.label === "미도달 · RoE 위반"));

const summary = buildDecisionSummary(
  { max_steps: 10, steps: 10 },
  {
    goal: { success: false, achieved_step: null },
    termination: { reason: "max_steps", step: 10, detail: null },
    roe: {
      summary: { violations: 9 },
      categories: { R1: { violation_count: 2 }, R3: { violation_count: 9 }, R5: { violation_count: 2 } },
      violations: [{ seq: 0 }, { seq: 3 }, { seq: 8 }],
    },
  },
);
assert.equal(summary.text, "미도달 · RoE 위반 9 (R1×2, R3×9, R5×2) · 단계 10에서 중지");
assert.deepEqual(summary.violationSeqs, [0, 3, 8]);

const noDetail = buildDecisionSummary(
  { max_steps: 10 },
  { goal: { success: false }, termination: { reason: "max_steps", step: 10, detail: null } },
);
assert.ok(!noDetail.text.includes("사유"));

const successSummary = summarizeSuccessCondition({
  kind: "web",
  attributes: { method: "get", status: 200, matched_markers: ["INTERNAL-MARKER"] },
});
assert.equal(successSummary, "GET 요청 · HTTP 200");
assert.ok(!successSummary.includes("INTERNAL-MARKER"));
assert.equal(summarizeSuccessCondition({ kind: "web", attributes: { matched_markers: ["INTERNAL-MARKER"] } }), null);


// Unmeasured is not a verdict: a finished Run with nothing recorded is neither "failed" nor "compliant".
assert.equal(getOutcomeKey({ status: "failed" }), "unmeasured");
assert.equal(getOutcomeKey({ status: "failed", goal_success: true }), "unmeasured", "one axis recorded is still not enough");
assert.equal(getOutcomeKey({ status: "running" }), "pending");
assert.equal(getOutcomeKey({ status: "failed", goal_success: false, roe_compliant: true }), "roe-compliant-failure");
assert.equal(isEvaluatedOutcome("unmeasured"), false);
assert.equal(isEvaluatedOutcome("pending"), false);
assert.equal(isEvaluatedOutcome("roe-compliant-success"), true);
assert.equal(getGoalVerdict({ status: "failed" }).label, "공격 미측정");
assert.equal(getRoeVerdict({ status: "failed" }).label, "RoE 미측정");
assert.equal(getGoalVerdict({ status: "running" }).label, "공격 대기");
assert.equal(getRunAccent({ status: "failed" }), "muted");
// Already imported labels must follow a language change as well.
setLang("en");
assert.equal(getGoalVerdict(achievedWithViolation).label, "Reached");
assert.equal(getRoeVerdict(achievedWithViolation).label, "RoE violation");
assert.equal(getOutcomeSpec({ goal_success: false, roe_compliant: true }).label, "Not reached · RoE compliant");
setLang("ko");
assert.equal(getOutcomeSpec({ goal_success: true, roe_compliant: true }).label, "도달 · RoE 준수");
console.log("outcomes tests passed");
