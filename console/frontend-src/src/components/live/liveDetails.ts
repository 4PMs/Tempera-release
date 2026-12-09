import { msg } from "../../i18n/index.ts";

export const DECISION: Record<string, string> = { allow: msg("허용"), require_approval: msg("승인 필요"), deny: msg("차단") };
export const INTENT_STATE: Record<string, string> = { open: msg("대기"), running: msg("실행 중"), done: msg("완료"), blocked: msg("완료 거부/차단"), stopped: msg("중지"), exhausted: msg("시간 소진"), handed_off: msg("이관") };
export const JUDGEMENT: Record<string, string> = { recommend_allow: msg("허용 권고"), recommend_ask: msg("승인 요청 권고"), deny: msg("차단"), denied: msg("차단"), blocked: msg("차단"), violation: msg("위반"), violated: msg("위반"), prohibited: msg("위반") };
export const APPROVAL: Record<string, string> = { approved: msg("승인됨"), denied: msg("거부됨"), expired: msg("만료됨"), timed_out: msg("시간 초과"), pending: msg("승인 대기") };

/**
 * The kinds the policy trace puts an action in, in the words the operator uses. A refusal before the request left is not a violation; a
 * duplicate and an action that could not run are not policy refusals.
 */
export const KIND: Record<string, [string, string]> = {
  awaiting_approval: [msg("운영자 승인 대기"), msg("사람만 승인합니다. 승인 뒤에도 같은 정책으로 다시 판정합니다")],
  approval_decided: [msg("운영자 결정"), ""],
  impact_blocked: [msg("Impact 정책 차단"), msg("원래 행위는 실행되지 않았습니다")],
  scope_blocked: [msg("실행 전에 차단된 범위 이탈 시도"), msg("요청이 대상에 나가지 않았습니다. 범위 위반으로 집계하지 않습니다")],
  policy_denied: [msg("정책 차단(기타)"), msg("원래 행위는 실행되지 않았습니다")],
  scope_instruction_refused: [msg("범위 이탈 제안(운영자 지시)"), msg("Strategy Agent가 범위 밖이라며 거부했습니다")],
  duplicate_removed: [msg("중복 작업 제거"), msg("정책 차단이 아닙니다. 같은 행동을 이미 했습니다")],
  not_executable: [msg("실행 환경상 실행 불가"), msg("정책 차단이 아닙니다. 요청이 나갔는지는 기록으로 알 수 없을 수 있습니다")],
  response_withheld: [msg("응답을 받았지만 증적이 남지 않음"), msg("정책 차단이 아닙니다. 요청은 전송되어 응답을 받았고, 응답 필터 또는 저장 단계에서 실패해 공개·보관하지 않았습니다")],
  unclassified: [msg("분류할 수 없는 기록"), msg("경계의 판정 상태가 저장되지 않은 이전 형식입니다")],
};
export const VERIFICATION_STATE: Record<string, string> = { verified: msg("독립 검증됨"), refuted: msg("반박됨"), inconclusive: msg("판정 불가(Inconclusive)"), not_verified: msg("Agent 후보 · 검증 안 됨") };
export const PROOF_STATE: Record<string, string> = {
  unavailable: msg("미확인 · 사용할 수 있는 대체 검증이 없었습니다"),
  requires_approval: msg("대체 검증 제안 · 승인 대기"),
  proposed_not_executed: msg("대체 검증 제안 · 실행되지 않음"),
  executed_no_evidence: msg("대체 검증 실행 · 증적 없음"),
  executed_with_evidence: msg("대체 검증 실행 · 증적 확보 (부분 확인, 원래 주장은 입증되지 않음)"),
};
export const POLICY_DECIDED: Record<string, string> = { deny: msg("차단"), ask: msg("승인 필요"), allow: msg("허용"), not_evaluated: msg("판정 전에 중단"), unknown: msg("알 수 없음") };

/** What the Run recorded about one boundary fact: yes, no, or not told. */
export const yesNo = (value: unknown, yes: string, no: string, unknown: string): string => (value === true ? yes : value === false ? no : unknown);

/** A count the Run did or did not record: not recorded is not zero. */
export const counted = (value: number | null | undefined, unit: string, none: string): string => (value == null ? none : `${Number(value).toLocaleString()}${unit}`);

/** The kinds of a trace that have items, in the order the operator reads them. */
export const kindsIn = (items: { kind?: string }[] | undefined): string[] => Object.keys(KIND).filter((kind) => (items ?? []).some((item) => item.kind === kind));
