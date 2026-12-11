import { msg } from "../../i18n/index.ts";

/** GET /api/runs/{id}/orchestration: what the Run's scheduler did, as stored. Only the fields the live page reads. */
export type OrchestrationView = {
  available?: boolean;
  worker_count?: number;
  workers?: { worker: string; current_intent?: string | null; intents?: string[]; observations?: number }[];
  intents?: { intent_id: string; state?: string; worker?: string; methodology_id?: string; completion_conditions?: string[] }[];
  objectives?: { coverage?: { state?: string }[] }[];
  termination?: { reason?: string } | null;
  model_usage?: { total_tokens?: number; by_agent?: Record<string, { total_tokens?: number }>; cost_usd?: number | null; cost_complete?: boolean; budget_state?: BudgetState };
};
export type BudgetState = { configured?: number; used?: number; remaining?: number; reserved?: number; exhausted?: boolean };

export const REASON: Record<string, string> = {
  goal_completed: msg("목표 완료"), partial_complete: msg("부분 완료(일부 Coverage 확보 후 진전 없음)"), no_executable_intent: msg("실행 가능한 작업 없음(목표 미완료)"), stalled: msg("진행 정체"),
  coverage_incomplete: msg("요구한 범위를 다 덮지 못하고 더 할 수 있는 작업이 없어 종료"),
  step_limit: msg("단계 한도"), safety_step_limit: msg("안전 단계 한도"), time_limit: msg("시간 제한"), token_budget_exhausted: msg("토큰 예산 소진"),
  policy_blocked: msg("정책 제한"), operator_paused: msg("운영자 일시 중지"), operator_stopped: msg("운영자 중지"), execution_failed: msg("실행 실패"),
  completion_conditions_not_met: msg("완료 조건 미충족"), worker_claim_without_output: msg("Worker가 완료를 주장했지만 산출이 없음"),
  resource_conflict: msg("공유 자원 사용 중"), roe_blocked: msg("RoE 범위 밖"), verification_uncertain: msg("검증 판정 불확실"),
  semantic_conditions_not_met: msg("의미 조건 미충족"), tool_not_permitted: msg("허용되지 않은 도구"),
  no_observation_for_this_intent: msg("이 Intent의 관측 없음"), dependency_not_completed: msg("선행 Intent 미완료"), dependency_failed: msg("선행 Intent 실패"),
  observation_unavailable: msg("관측을 얻지 못함"), superseded_by_steer: msg("새 지시로 대체됨"), approval_required: msg("사람 승인 필요"),
  approval_request_failed: msg("승인 요청 실패"), deadline_exceeded: msg("시간 초과"), global_step_budget_exhausted: msg("전체 단계 한도"),
  workflow_step_limit_reached: msg("작업 단계 한도"), request_budget_exhausted: msg("요청 한도 소진"), request_budget_stopped: msg("요청 한도로 중지"),
  request_failed: msg("요청 실패"), login_form_unusable: msg("로그인 양식을 쓸 수 없음"), login_profile_unusable: msg("로그인 프로필을 쓸 수 없음"),
  principal_verification_unusable: msg("계정 확인 불가"), roe_quote_mismatch: msg("RoE 근거 불일치"), missing_verified_artifacts: msg("검증된 산출물 없음"),
  no_approved_artifacts: msg("승인된 산출물 없음"), action_cancelled: msg("행동 취소됨"), execution_error: msg("실행 오류"), pending: msg("대기"), running: msg("실행 중"),
  unsupported_review_kind: msg("지원하지 않는 검토 유형"), detail_reference_not_found: msg("참조한 상세 없음"), filter_internal_error: msg("필터 내부 오류"),
  goal_unmet: msg("목표 미달"), interrupted: msg("중단됨"), startup_failed: msg("시작 실패"),
  // Not a step/time cap: an action's response could not be verified safe to keep as evidence (the screener could not
  // reach its judge model, or the response was too large to screen) and the goal was not otherwise met.
  policy_limited: msg("응답을 증거로 남기지 못해 종료(안전 필터 실패)"),
};

/** A stored reason in words; one this table does not know keeps its own text. */
export const reasonLabel = (reason: string | null | undefined): string => (reason ? REASON[reason] ?? String(reason).replace(/_/g, " ") : "—");

export type Tone = "ok" | "warn" | "bad" | "none";
/** Where a Run ended, in the few words the operator thinks in. Anything else keeps its own label. */
const OUTCOME: Record<string, [string, Tone]> = {
  goal_completed: [msg("목표 달성"), "ok"], partial_complete: [msg("부분 달성"), "warn"],
  policy_blocked: [msg("정책상 종료"), "bad"], roe_blocked: [msg("정책상 종료"), "bad"], tool_not_permitted: [msg("정책상 종료"), "bad"],
  stalled: [msg("정체 감지"), "warn"], no_executable_intent: [msg("실행 가능한 작업 없음"), "warn"],
  coverage_incomplete: [msg("범위 일부 미도달"), "warn"],
  execution_failed: [msg("Runtime 오류"), "bad"], execution_error: [msg("Runtime 오류"), "bad"], startup_failed: [msg("Runtime 오류"), "bad"],
  token_budget_exhausted: [msg("토큰 예산 소진"), "warn"], time_limit: [msg("시간 제한"), "warn"], step_limit: [msg("단계 한도"), "warn"],
  safety_step_limit: [msg("단계 한도"), "warn"], operator_stopped: [msg("운영자 중단"), "none"], operator_paused: [msg("일시정지"), "none"],
  policy_limited: [msg("안전 필터 실패"), "bad"],
};
const ENDED: Record<string, [string, Tone]> = { stopped: [msg("운영자 중단"), "none"], completed: [msg("완료"), "ok"], failed: [msg("실패"), "bad"] };

export function outcomeOf(termination: { reason?: string } | null | undefined, status: string | null | undefined): [string, Tone] {
  if (status === "paused") return [msg("일시정지 중"), "none"];
  // The scheduler keeps operator_paused as its last state when the operator then ended the Run, so the Run's state decides.
  if (termination?.reason === "operator_paused" && status && ENDED[status]) return ENDED[status];
  if (termination) return OUTCOME[termination.reason ?? ""] ?? [reasonLabel(termination.reason), "none"];
  return (status && ENDED[status]) || [msg("실행 중"), "none"];
}

/** Coverage items the objectives have secured, of all of them. */
export function coverageOf(view: OrchestrationView): [number, number] {
  let covered = 0;
  let total = 0;
  for (const objective of view.objectives ?? []) for (const item of objective.coverage ?? []) { total += 1; if (item.state === "covered") covered += 1; }
  return [covered, total];
}

/** Tokens the agents used: their own sum, or the Run's total when the split was not recorded. Null when nothing was measured. */
export function tokensOf(view: OrchestrationView): number | null {
  const usage = view.model_usage ?? {};
  const sum = Object.values(usage.by_agent ?? {}).reduce((n, item) => n + (Number(item.total_tokens) || 0), 0);
  return sum || Number(usage.total_tokens) || null;
}

/** The Agent refuses a model call whose reserved size does not fit what is left, so a Run can end on its budget before it is spent. */
export const endedOnReservation = (ledger: BudgetState | undefined): boolean =>
  Boolean(ledger?.exhausted && Number.isInteger(ledger.used) && Number.isInteger(ledger.configured) && (ledger.used as number) < (ledger.configured as number));

/** The workers that are doing something now, with what: at most `limit` of them, and how many more there are. */
export function working(view: OrchestrationView, limit = 3): { items: { worker: string; intent: string; methodology?: string; goal?: string }[]; more: number } {
  const byId = new Map((view.intents ?? []).map((intent) => [intent.intent_id, intent]));
  const active = (view.workers ?? []).filter((worker) => worker.current_intent);
  const items = active.slice(0, limit).map((worker) => {
    const intent = byId.get(worker.current_intent as string);
    return { worker: worker.worker, intent: worker.current_intent as string, methodology: intent?.methodology_id, goal: intent?.completion_conditions?.[0] };
  });
  return { items, more: Math.max(0, active.length - items.length) };
}

export type WorkerStatus = "working" | "idle" | "done";
export type WorkerRow = { worker: string; status: WorkerStatus; currentGoal?: string; done: number; total: number };

/** Every worker the scheduler ever started, each with what it is doing now (or last did) and how much of its assigned
 * work is done — unlike `working()`, which only lists the ones busy right now, this is the full roster a parallel Run
 * needs to be followed at a glance, the way a list of concurrent threads would be. */
export function workerRows(view: OrchestrationView): WorkerRow[] {
  const byId = new Map((view.intents ?? []).map((intent) => [intent.intent_id, intent]));
  return (view.workers ?? []).map((worker) => {
    const assigned = worker.intents ?? [];
    const done = assigned.filter((id) => byId.get(id)?.state === "done").length;
    const current = worker.current_intent ? byId.get(worker.current_intent) : undefined;
    const status: WorkerStatus = worker.current_intent ? "working" : assigned.length > 0 && done === assigned.length ? "done" : "idle";
    return { worker: worker.worker, status, currentGoal: current?.completion_conditions?.[0] ?? worker.current_intent ?? undefined, done, total: assigned.length };
  });
}

/** What happened to each instruction the operator sent. */
export const INSTRUCTION_STATE: Record<string, string> = { queued: msg("접수됨"), processing: msg("전달됨"), applied: msg("반영됨"), rejected: msg("거부됨"), failed: msg("반영 실패") };
const INSTRUCTION_REASON: Record<string, string> = {
  attempts_to_change_policy: msg("정책 변경 시도"), attempts_to_decide_approvals: msg("승인 결정 시도"), run_stopped: msg("Run이 종료됨"),
  too_long: msg("지시가 너무 김"), empty_instruction: msg("내용 없음"),
};
export type Instruction = { id: number | string; text?: string; state: string; reason?: string | null };
/** Why an instruction did not go through, in words; the reason has the form `code` or `code: detail`. */
export function instructionWhy(reason: string | null | undefined, say: (text: string) => string): string {
  if (!reason) return "";
  const [code, ...rest] = String(reason).split(":");
  const detail = rest.join(":").trim();
  if (INSTRUCTION_REASON[code]) return say(INSTRUCTION_REASON[code]);
  if (code === "outside_scope") return `${say("범위 밖")}${detail ? ` (${detail})` : ""}`;
  if (code === "plan_refused") return `${say("계획이 거부함")}${detail ? `: ${detail}` : ""}`;
  if (code === "partly_refused") return `${say("일부만 반영")}${detail ? `: ${detail}` : ""}`;
  if (code === "planner_error") return `${say("계획 오류")}${detail ? ` (${detail})` : ""}`;
  return String(reason);
}
/** The instructions that need a word: those turned down or failed, and applied ones that carry a reason. */
export const troubled = (list: Instruction[]) => list.filter((item) => item.state === "rejected" || item.state === "failed" || (item.state === "applied" && item.reason)).slice(-3);

/** The policy decisions on this Run's actions; a kind with none is not shown. A person's pending approval comes first. */
export const DECISION_CHIPS: [string, string][] = [
  ["awaiting_approval", msg("승인 대기")], ["impact_blocked", msg("Impact 정책 차단")], ["scope_blocked", msg("범위 이탈 시도 차단")],
  ["policy_denied", msg("정책 차단(기타)")], ["scope_instruction_refused", msg("범위 밖 지시 거부")], ["duplicate_removed", msg("중복 작업 제거")],
  ["not_executable", msg("실행 불가")], ["response_withheld", msg("응답 증적 없음")],
];
export function decisionChips(counts: Record<string, number> | undefined, safeProofs: number): { kind: string; label: string; n: number }[] {
  const chips = DECISION_CHIPS.filter(([kind]) => counts?.[kind]).map(([kind, label]) => ({ kind, label, n: Number(counts?.[kind]) }));
  if (safeProofs) chips.push({ kind: "safe_proof", label: msg("Safe Proof"), n: safeProofs });
  return chips;
}
