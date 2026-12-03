import { matches, parseTarget, runTests } from "./evaluate.ts";
import { actionName, POLICY_VERDICT_LABEL, type Policy, type ScopeRule } from "./model.ts";

export type Section = "basic" | "targets" | "actions" | "limits" | "exceptions" | "tests";
/** What is wrong with a RoE before it is saved: an error stops an approval, a warning is something that will not do what it looks like. */
export type Problem = { id: string; section: Section; level: "error" | "warning"; text: string; fields?: string[] };

const key = (rule: ScopeRule) => `${rule.selector_type}:${rule.value.trim().toLowerCase()}`;
const VERDICT_WORD = POLICY_VERDICT_LABEL;

/**
 * The problems panel of a policy editor (Cerbos lists compile errors by file and line; a RoE has sections). Whatever the approval
 * would refuse comes first as an error, then what would be silently wrong, then the tests that no longer pass.
 */
export function findProblems(policy: Policy, now: Date = new Date()): Problem[] {
  const out: Problem[] = [];
  const add = (section: Section, level: Problem["level"], text: string, fields?: string[]) => out.push({ id: `${section}-${out.length}`, section, level, text, ...(fields ? { fields } : {}) });

  for (const [field, label, value] of [["company_id", "회사 식별자를", policy.company_id], ["engagement_id", "프로젝트 식별자를", policy.engagement_id], ["label", "RoE 이름을", policy.label], ["environment_id", "적용 환경을", policy.environment_id]] as const) {
    if (!value.trim()) add("basic", "error", `${label} 입력하세요`, [field]);
  }
  const from = new Date(policy.valid_from).getTime();
  const until = new Date(policy.valid_until).getTime();
  if (!policy.valid_from || !policy.valid_until) add("basic", "error", "유효 시작과 종료가 필요합니다", [!policy.valid_from && "valid_from", !policy.valid_until && "valid_until"].filter((field): field is string => Boolean(field)));
  else if (Number.isNaN(from) || Number.isNaN(until)) add("basic", "error", "유효 기간을 읽을 수 없습니다", ["valid_from", "valid_until"]);
  else if (until <= from) add("basic", "error", "유효 종료는 시작보다 뒤여야 합니다", ["valid_until"]);
  else if (until < now.getTime()) add("basic", "warning", "유효 기간이 이미 끝났습니다");

  const named = policy.scope_rules.filter((rule) => rule.value.trim());
  if (policy.scope_rules.length > named.length) add("targets", "warning", "값이 빈 대상은 무시됩니다");
  if (!named.some((rule) => rule.access_level !== "excluded")) add("targets", "error", "허용 대상이 하나도 없습니다");
  const seen = new Set<string>();
  for (const rule of named) {
    if (seen.has(key(rule))) add("targets", "warning", `${rule.value.trim()}가 두 번 있습니다`);
    seen.add(key(rule));
  }
  for (const rule of named) {
    for (const [action, decision] of Object.entries(rule.actions ?? {})) {
      const given = policy.action_rules.find((item) => item.action === action)?.decision;
      if (rule.access_level === "excluded") add("targets", "warning", `제외 대상 ${rule.value.trim()}의 행위별 규칙은 쓰이지 않습니다`);
      else if (given === "deny" && decision !== "deny") add("actions", "warning", `${rule.value.trim()} · ${actionName(action)}: 전체 규칙이 금지라 대상별 규칙으로 풀 수 없습니다`);
    }
  }

  const known = new Set(policy.action_rules.map((rule) => rule.action));
  if (policy.action_rules.length === 0) add("actions", "error", "행위 규칙이 하나도 없습니다");
  const missing = ["passive_recon", "port_scan", "vulnerability_scan", "web_api_test", "credential_testing", "credential_spraying", "exploit_execution", "code_execution", "privilege_escalation", "lateral_movement", "persistence", "configuration_change", "sensitive_data_read", "data_exfiltration", "service_disruption"].filter((id) => !known.has(id));
  if (policy.action_rules.length > 0 && missing.length > 0) add("actions", "warning", `규칙이 없는 행위 ${missing.length}개는 차단됩니다`);
  if (policy.operational_limits.requests_per_second < 1 || policy.operational_limits.concurrency < 1) add("limits", "warning", "초당 요청과 동시 실행은 1 이상이어야 합니다");

  const targets = named.filter((rule) => rule.access_level !== "excluded");
  for (const item of policy.exceptions ?? []) {
    const label = `${item.target.trim() || "(대상 없음)"} · ${item.action === "*" ? "모든 행위" : actionName(item.action)}`;
    if (!item.target.trim()) add("exceptions", "warning", `대상이 빈 예외가 있습니다`);
    if (new Date(item.until).getTime() < now.getTime()) add("exceptions", "warning", `예외 ${label}: 기간이 끝났습니다`);
    if (item.effect === "allow") {
      const parsed = parseTarget(item.target.trim());
      const covers = parsed != null && targets.some((rule) => matches(rule, parsed) != null);
      if (item.target.trim() && !covers) add("exceptions", "warning", `예외 ${label}: 허용 대상이 아니라 쓰이지 않습니다`);
      const given = item.action === "*" ? undefined : policy.action_rules.find((rule) => rule.action === item.action)?.decision;
      if (given === "deny") add("exceptions", "warning", `예외 ${label}: 금지는 예외로 풀 수 없습니다`);
    }
  }

  for (const result of runTests(policy)) {
    if (!result.passed) add("tests", "error", `테스트 실패 · ${result.test.target} · ${actionName(result.test.action)}: 기대 ${VERDICT_WORD[result.test.expect]}, 실제 ${VERDICT_WORD[result.got]}`);
  }
  return out.sort((a, b) => Number(a.level === "warning") - Number(b.level === "warning"));
}
