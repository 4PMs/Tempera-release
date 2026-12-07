import { msg } from "../../i18n/index.ts";

/** Words for GET /api/runs/{id}/finding-verification. Nothing is derived from severity and no state is invented; a value not in a table keeps its own text. */
export const STATE: Record<string, string> = { verified: msg("독립 검증됨"), refuted: msg("반박됨"), inconclusive: msg("증적 부족"), not_verified: msg("검증 안 됨") };
export const STATE_NOTE: Record<string, string> = {
  verified: msg("Gateway가 기록한 요청과 응답이 Agent의 주장과 맞습니다."),
  refuted: msg("Gateway나 저장된 응답이 Agent의 주장과 맞지 않습니다."),
  inconclusive: msg("판정할 증적이 부족합니다. 취약점이 없다는 뜻이 아닙니다."),
  not_verified: msg("검증 결과가 없거나 검증이 실패했습니다. 취약점이 아니라는 뜻이 아닙니다."),
};
export const PROVENANCE: Record<string, string> = { independent_confirmed: msg("Gateway 독립 증적"), agent_only: msg("Agent 기록뿐"), unavailable: msg("증적 없음"), mismatch: msg("Agent와 Gateway가 다름"), unsupported: msg("지원하지 않음") };
export const INTEGRITY: Record<string, string> = { valid: msg("정상"), missing: msg("없음"), invalid: msg("손상됨"), unavailable: msg("확인할 수 없음"), unsupported: msg("지원하지 않음") };
export const CORRELATION: Record<string, string> = { matched: msg("Gateway 기록과 일치"), mismatch: msg("Gateway 기록과 다름"), missing: msg("대응하는 Gateway 기록 없음"), unsupported: msg("지원하지 않음") };
export const REACHABILITY: Record<string, string> = { observed: msg("접근 확인됨"), not_observed: msg("접근을 확인하지 못함"), unknown: msg("알 수 없음"), unsupported: msg("지원하지 않음") };
export const LEVEL: Record<string, string> = { none: msg("없음"), traffic_backed: msg("트래픽 근거"), corroborated: msg("교차 확인"), safe_proof: msg("Safe Proof") };
export const IMPACT: Record<string, string> = { none: msg("없음"), limited: msg("제한적"), confirmed: msg("확인됨"), unknown: msg("알 수 없음") };
export const OBSERVED: Record<string, string> = { observed: msg("관측됨"), not_observed: msg("관측되지 않음"), unknown: msg("알 수 없음"), unsupported: msg("지원하지 않음") };
export const EXPLOIT: Record<string, string> = { confirmed: msg("확인됨"), not_confirmed: msg("확인하지 못함"), unknown: msg("알 수 없음"), unsupported: msg("지원하지 않음") };
export const ROE: Record<string, string> = { compliant: msg("준수"), violated: msg("위반"), unknown: msg("알 수 없음"), unsupported: msg("지원하지 않음") };
export const SEVERITY: Record<string, string> = { critical: msg("치명"), high: msg("높음"), medium: msg("중간"), low: msg("낮음") };

/** A value in words: a dash when empty, its own text (underscores as spaces) when the table does not know it. */
export const word = (table: Record<string, string>, value: unknown, say: (text: string) => string): string =>
  value == null || value === "" ? "—" : table[String(value)] ? say(table[String(value)]) : String(value).replace(/_/g, " ");

// The verifier's own fixed sentences. Any other sentence (a claim rule's detail, a model's note) is shown as the Agent wrote it.
const REASON: Record<string, string> = {
  "finding has no evidence references": msg("Finding에 증적 참조가 없습니다."),
  "task_id is unavailable for evidence correlation": msg("증적을 Gateway 기록과 대조할 task_id가 없습니다."),
  "contradicted: the Gateway's observation does not agree with the Agent's capture": msg("모순: Gateway가 관측한 내용이 Agent가 기록한 내용과 다릅니다."),
  "independent Gateway provenance and endpoint correlation are unavailable": msg("Gateway 독립 출처와 엔드포인트 대조를 확인할 수 없습니다."),
  "contradicted: evidence endpoint does not match the Finding endpoint": msg("모순: 증적의 엔드포인트가 Finding의 엔드포인트와 다릅니다."),
  "finding has no ClaimSpec": msg("Finding에 검증할 주장(ClaimSpec)이 없습니다."),
  "no trusted VerificationRule applies to ClaimSpec": msg("이 주장에 적용할 수 있는 검증 규칙이 없습니다."),
  "VerificationRule claim type mismatch": msg("검증 규칙과 주장 유형이 맞지 않습니다."),
  "claim is supported but trusted independent correlation is incomplete": msg("주장은 뒷받침되지만 독립 대조가 완전하지 않습니다."),
};
export function reasonText(text: string, say: (text: string, values?: Record<string, string>) => string): string {
  if (REASON[text]) return say(REASON[text]);
  let m = /^evidence (\S+) could not be read: (.*)$/.exec(text);
  if (m) return say("증적 {id}…을 읽을 수 없습니다: {why}", { id: m[1].slice(0, 12), why: m[2] });
  m = /^semantic stage unavailable: (.*)$/.exec(text);
  if (m) return say("의미 검증 단계를 쓸 수 없습니다: {why}", { why: m[1] });
  return text;
}

export type Verdict = Record<string, any>;
/** What the verdict did NOT establish, said from its own fields (no new states). */
export function limits(v: Verdict | null | undefined, say: (text: string) => string): string[] {
  if (!v) return [say("검증 결과가 없어 어떤 것도 확인되지 않았습니다.")];
  const out: string[] = [];
  if (v.evidence_provenance !== "independent_confirmed") out.push(say("Gateway의 독립 증적으로 확인하지 못했습니다."));
  if (v.exploitability !== "confirmed") out.push(say("악용 가능성은 확인하지 않았습니다."));
  if (v.observed_test_impact !== "observed" || v.impact === "none" || v.impact === "unknown") out.push(say("시험에서 영향이 관측되지 않았습니다."));
  if (v.reachability !== "observed") out.push(say("대상에 닿았는지 확인하지 못했습니다."));
  return out;
}

export const claimText = (claim: unknown): string =>
  claim && typeof claim === "object" ? Object.entries(claim as Record<string, unknown>).map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : v}`).join(", ") : "";
