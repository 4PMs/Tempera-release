import { accessName, actionName, POLICY_DECISION_LABEL, type Decision, type Policy, type ScopeRule } from "./model.ts";

/** One thing that differs between two versions of a RoE, written the way a version history lists a change: the item, what it was, what it is. */
export type Change = { item: string; from: string; to: string };

const DECISION_WORD = POLICY_DECISION_LABEL;
const key = (rule: ScopeRule) => `${rule.selector_type}:${rule.value.trim().toLowerCase()}`;
const named = (rule: ScopeRule) => `${rule.value.trim()} · ${accessName(rule.access_level)}`;
const NONE = "없음";

/** What changed from `before` to `after`. No `before` is a first version: nothing is listed as changed. */
export function diffPolicies(before: Policy | undefined, after: Policy): Change[] {
  if (!before) return [];
  const out: Change[] = [];
  const same = (item: string, from: unknown, to: unknown) => {
    const a = from == null || from === "" ? NONE : String(from);
    const b = to == null || to === "" ? NONE : String(to);
    if (a !== b) out.push({ item, from: a, to: b });
  };
  same("RoE 이름", before.label, after.label);
  same("회사 식별자", before.company_id, after.company_id);
  same("유효 시작", before.valid_from, after.valid_from);
  same("유효 종료", before.valid_until, after.valid_until);
  same("시간대", before.timezone, after.timezone);

  const was = new Map(before.scope_rules.filter((rule) => rule.value.trim()).map((rule) => [key(rule), rule]));
  const now = new Map(after.scope_rules.filter((rule) => rule.value.trim()).map((rule) => [key(rule), rule]));
  for (const [id, rule] of now) {
    const old = was.get(id);
    if (!old) out.push({ item: "대상 추가", from: NONE, to: named(rule) });
    else if (old.access_level !== rule.access_level || old.include_subdomains !== rule.include_subdomains) out.push({ item: `대상 ${rule.value.trim()}`, from: named(old), to: named(rule) });
  }
  for (const [id, rule] of was) if (!now.has(id)) out.push({ item: "대상 삭제", from: named(rule), to: NONE });

  for (const [id, rule] of now) {
    const old = was.get(id);
    for (const action of new Set([...Object.keys(old?.actions ?? {}), ...Object.keys(rule.actions ?? {})])) {
      const a = old?.actions?.[action]; const b = rule.actions?.[action];
      if (a !== b) out.push({ item: `대상 ${rule.value.trim()} · ${actionName(action)}`, from: a ? DECISION_WORD[a] : "전체 규칙", to: b ? DECISION_WORD[b] : "전체 규칙" });
    }
  }

  const decided = (policy: Policy, action: string): string => { const found = policy.action_rules.find((rule) => rule.action === action)?.decision; return found ? DECISION_WORD[found] : NONE; };
  for (const action of new Set([...before.action_rules, ...after.action_rules].map((rule) => rule.action))) same(`행위 ${actionName(action)}`, decided(before, action), decided(after, action));

  same("초당 요청", before.operational_limits.requests_per_second, after.operational_limits.requests_per_second);
  same("동시 실행", before.operational_limits.concurrency, after.operational_limits.concurrency);
  same("타임아웃(초)", before.operational_limits.timeout_seconds, after.operational_limits.timeout_seconds);
  same("허용 시간·운영 메모", before.operational_limits.window_notes, after.operational_limits.window_notes);
  same("자격증명 사용", before.credential_policy.use, after.credential_policy.use);
  same("민감정보 열람", before.data_policy.viewing, after.data_policy.viewing);
  same("데이터 반출", before.data_policy.export, after.data_policy.export);
  same("보존 기간(일)", before.data_policy.retention_days, after.data_policy.retention_days);
  same("비상 연락처", before.approval_policy.emergency_contact, after.approval_policy.emergency_contact);
  same("중단 조건", before.stop_conditions.filter(Boolean).join(" / "), after.stop_conditions.filter(Boolean).join(" / "));
  same("예외 규칙 수", (before.exceptions ?? []).length, (after.exceptions ?? []).length);
  same("테스트 케이스 수", (before.test_cases ?? []).length, (after.test_cases ?? []).length);
  return out;
}
