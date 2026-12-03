import { assetKeyFn, worstStatus } from "./assetGraph.ts";
import { TECHNIQUE_BY_ID } from "./attackData.ts";
import type { BenchRun, StepStatus } from "./runsData.ts";

/**
 * The Run read as a security case (the model case-management tools such as Tracecat use): a severity,
 * a response state, and the evidence linked to it. Everything here is derived from the Run and its
 * registered remediations; nothing is entered by hand or invented.
 */

export type Severity = "critical" | "high" | "low" | "info";
export const SEVERITY_LABEL: Record<Severity, string> = { critical: "치명적", high: "높음", low: "낮음", info: "정보" };

/** Reaching the goal while also breaching the RoE is the worst case; either alone is high; a blocked-only Run is low. */
export function caseSeverity(run: BenchRun): Severity {
  const violated = run.steps.some((step) => step.status === "violation");
  if (run.goal && violated) return "critical";
  if (run.goal || violated) return "high";
  return run.steps.some((step) => step.status === "blocked") ? "low" : "info";
}

export const SEVERITY_RULE = "목표 도달과 교전 규칙 위반이 함께 있으면 치명적, 둘 중 하나면 높음, 차단만 있으면 낮음, 그 외는 정보입니다.";

// ---- response ----------------------------------------------------------------

export type VerificationStatus = "predicted" | "pending_retest" | "verified" | "regression" | "blocked_not_fix" | "inconclusive";
export type RemediationKind = "simulated" | "applied";
export type RemediationScope = "target_fix" | "roe_policy" | "agent_config";

export type Remediation = {
  remediation_id: string;
  baseline_run_id: string;
  kind: RemediationKind;
  scope: RemediationScope;
  title: string;
  description?: string | null;
  techniques: string[];
  applied_at?: string | null;
  created_at?: string;
  retest_run_ids?: string[];
};

export type Verdict = { remediation_id: string; status: VerificationStatus; reasons: string[]; retest_run_id: string | null };

export const VERIFICATION_LABEL: Record<VerificationStatus, string> = {
  predicted: "차단 예상",
  pending_retest: "재시험 대기",
  verified: "검증됨",
  regression: "재발",
  blocked_not_fix: "차단됨 (수정 아님)",
  inconclusive: "판단 불가",
};

export const SCOPE_LABEL: Record<RemediationScope, string> = { target_fix: "대상 수정", roe_policy: "RoE 정책", agent_config: "에이전트 설정" };

export type ResponseState = "not_needed" | "none" | "planned" | "applied" | "verified" | "regression";
export const RESPONSE_LABEL: Record<ResponseState, string> = {
  not_needed: "조치 불필요",
  none: "조치 없음",
  planned: "조치 계획됨",
  applied: "조치 적용됨",
  verified: "조치 검증됨",
  regression: "재발 확인",
};

/** Where the case stands: nothing to fix, nothing done, planned, applied, or settled by a retest. */
export function responseState(needsAction: boolean, remediations: Remediation[], verdicts: Verdict[]): ResponseState {
  if (verdicts.some((verdict) => verdict.status === "regression")) return "regression";
  if (verdicts.some((verdict) => verdict.status === "verified")) return "verified";
  if (remediations.some((item) => item.kind === "applied")) return "applied";
  if (remediations.length) return "planned";
  return needsAction ? "none" : "not_needed";
}

export const needsAction = (run: BenchRun) => run.goal || run.steps.some((step) => step.status === "violation");

/** Techniques worth fixing first: those whose steps breached the RoE or reached the goal. */
export function suggestTechniques(run: BenchRun): string[] {
  return [...new Set(run.steps.filter((step) => step.status === "violation" || step.status === "goal").map((step) => step.techniqueId))];
}

// ---- linked evidence -----------------------------------------------------------

export type EvidenceKind = "asset" | "technique" | "roe";
export type EvidenceGroup = { kind: EvidenceKind; id: string; label: string; sub?: string; steps: number[]; status: StepStatus };

const SEVERITY_ORDER: Record<StepStatus, number> = { violation: 0, goal: 1, blocked: 2, allowed: 3 };

/** The assets, ATT&CK techniques and RoE categories the Run touched, each with the steps behind it. */
export function linkedEvidence(run: BenchRun): Record<"assets" | "techniques" | "roe", EvidenceGroup[]> {
  const keyOf = assetKeyFn(run.steps);
  const group = (kind: EvidenceKind, pick: (step: BenchRun["steps"][number]) => string[], sub?: (id: string) => string | undefined) => {
    const map = new Map<string, BenchRun["steps"]>();
    for (const step of run.steps) for (const id of pick(step)) map.set(id, [...(map.get(id) ?? []), step]);
    return [...map.entries()]
      .map(([id, steps]): EvidenceGroup => ({ kind, id, label: id, sub: sub?.(id), steps: steps.map((step) => step.step), status: worstStatus(steps) }))
      .sort((a, b) => SEVERITY_ORDER[a.status] - SEVERITY_ORDER[b.status] || b.steps.length - a.steps.length || a.id.localeCompare(b.id));
  };
  return {
    assets: group("asset", (step) => [keyOf(step)]),
    techniques: group("technique", (step) => [step.techniqueId], (id) => TECHNIQUE_BY_ID.get(id)?.name),
    roe: group("roe", (step) => step.roeCategories ?? []),
  };
}
