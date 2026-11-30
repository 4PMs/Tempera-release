/**
 * What the evaluation page works out without asking the server: the sentence for a rule, what is wrong with a rule being typed, the numbers as
 * shown, and how one evaluation differs from another (which cases started failing, which started passing).
 */
import type { EvalCaseResult, EvalRule, EvalRuleType, EvalSummary } from "../../../api/client.ts";

export const RULE_TYPES: EvalRuleType[] = ["include_cwe", "exclude_cwe", "min_chunks", "max_words"];
export const RULE_LABEL: Record<EvalRuleType, string> = {
  include_cwe: "결과에 이 CWE가 있어야 함",
  exclude_cwe: "결과에 이 CWE가 없어야 함",
  min_chunks: "청크가 최소 몇 개",
  max_words: "프롬프트가 몇 단어 이하",
};

/** The rule as one line, as the table shows it. */
export function ruleText(rule: Pick<EvalRule, "type" | "value">): string {
  switch (rule.type) {
    case "include_cwe": return `결과에 ${rule.value} 있음`;
    case "exclude_cwe": return `결과에 ${rule.value} 없음`;
    case "min_chunks": return `청크 ${rule.value}개 이상`;
    default: return `프롬프트 ${Number(rule.value).toLocaleString("ko-KR")}단어 이하`;
  }
}

export const isNumeric = (type: EvalRuleType) => type === "min_chunks" || type === "max_words";

/** A rule as typed in the form: the value is always text there. */
export type RuleDraft = { type: EvalRuleType; value: string };

export function newRuleDraft(type: EvalRuleType = "include_cwe"): RuleDraft {
  return { type, value: "" };
}

/** What is wrong with a rule being typed, or null when the server will take it. */
export function ruleProblem(rule: RuleDraft): string | null {
  const value = rule.value.trim();
  if (!value) return "값을 입력하세요.";
  if (!isNumeric(rule.type)) return /^cwe-\d{1,5}$/i.test(value) ? null : "CWE-89 같은 형식으로 적어 주세요.";
  return /^\d+$/.test(value) && Number(value) >= 1 && Number(value) <= (rule.type === "max_words" ? 100000 : 100) ? null : "1 이상의 정수로 적어 주세요.";
}

export const toRules = (drafts: RuleDraft[]): EvalRule[] => drafts.map((draft) => ({ type: draft.type, value: isNumeric(draft.type) ? Number(draft.value.trim()) : draft.value.trim().toUpperCase() }));
export const toDrafts = (rules: EvalRule[]): RuleDraft[] => rules.map((rule) => ({ type: rule.type, value: String(rule.value) }));

/** Whether a case form can be saved: a question and at least one rule, every rule valid and none listed twice. */
export function caseProblem(question: string, drafts: RuleDraft[]): string | null {
  if (!question.trim()) return "검색어를 입력하세요.";
  if (drafts.length === 0) return "규칙을 하나 이상 추가하세요.";
  for (const draft of drafts) { const problem = ruleProblem(draft); if (problem) return problem; }
  const keys = toRules(drafts).map((rule) => `${rule.type}:${rule.value}`);
  return new Set(keys).size === keys.length ? null : "같은 규칙이 두 번 들어 있습니다.";
}

export const percent = (value: number | null | undefined) => (value == null ? "—" : `${Math.round(value * 100)}%`);
export const decimal = (value: number | null | undefined) => (value == null ? "—" : Math.round(value).toLocaleString("ko-KR"));

/** "+10%p" / "−5%p" / "±0": how the pass rate moved between two evaluations. */
export function passRateChange(current: EvalSummary, before: EvalSummary | null | undefined): string | null {
  if (!before || current.pass_rate == null || before.pass_rate == null) return null;
  const points = Math.round((current.pass_rate - before.pass_rate) * 100);
  return points === 0 ? "±0" : `${points > 0 ? "+" : "−"}${Math.abs(points)}%p`;
}

export type Change = "regressed" | "fixed" | "same" | "new";
export const CHANGE_LABEL: Record<Change, string> = { regressed: "통과 → 실패", fixed: "실패 → 통과", same: "변화 없음", new: "새 테스트 케이스" };

/** Each case of `current` against the same case in `before`. A case missing from `before` is new; one missing from `current` is not reported. */
export function compareRuns(current: EvalCaseResult[], before: EvalCaseResult[]): { changes: Map<string, Change>; regressed: number; fixed: number } {
  const earlier = new Map(before.map((result) => [result.case_id, result]));
  const changes = new Map<string, Change>();
  let regressed = 0;
  let fixed = 0;
  for (const result of current) {
    const was = earlier.get(result.case_id);
    let change: Change = "same";
    if (!was) change = "new";
    else if (was.passed && !result.passed) { change = "regressed"; regressed += 1; }
    else if (!was.passed && result.passed) { change = "fixed"; fixed += 1; }
    changes.set(result.case_id, change);
  }
  return { changes, regressed, fixed };
}

/** Failures first, then by the order the cases were written. */
export const failuresFirst = (results: EvalCaseResult[]) => [...results].sort((a, b) => Number(a.passed) - Number(b.passed));
