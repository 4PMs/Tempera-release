import type { Policy } from "./model.ts";

const DECISIONS = ["allow", "deny", "require_approval"];
const KEYS = ["company_id", "engagement_id", "label", "purpose", "owner", "reviewer", "test_type", "environment_id", "valid_from", "valid_until", "timezone", "scope_rules", "action_rules", "operational_limits", "credential_policy", "data_policy", "approval_policy", "objective_scope", "impact_policy", "required_protections", "stop_conditions", "test_cases", "exceptions"] as const;
const isObject = (value: unknown): value is Record<string, unknown> => typeof value === "object" && value !== null && !Array.isArray(value);

/**
 * The advanced way to edit a RoE: its whole policy as JSON (OPA-Dashboard keeps a form for the common case and a code editor for the rest).
 * Only the fields a RoE has are taken; a field of the wrong shape is refused with where it is, so nothing half-valid reaches the form.
 */
export function parsePolicyJson(text: string): { value: Partial<Policy>; error: "" } | { value: null; error: string } {
  let data: unknown;
  try { data = JSON.parse(text); } catch (error) { return { value: null, error: `JSON을 읽지 못했습니다: ${error instanceof Error ? error.message : "형식 오류"}` }; }
  if (!isObject(data)) return { value: null, error: "가장 바깥은 객체여야 합니다" };
  const out: Record<string, unknown> = {};
  for (const key of KEYS) if (key in data) out[key] = data[key];
  for (const key of ["company_id", "engagement_id", "label", "purpose", "owner", "reviewer", "test_type", "environment_id", "valid_from", "valid_until", "timezone"] as const) if (key in out && typeof out[key] !== "string") return { value: null, error: `${key}는 문자열이어야 합니다` };
  const scope = out.scope_rules;
  if (scope !== undefined) {
    if (!Array.isArray(scope)) return { value: null, error: "scope_rules는 배열이어야 합니다" };
    for (const [index, rule] of scope.entries()) if (!isObject(rule) || typeof rule.selector_type !== "string" || typeof rule.value !== "string" || typeof rule.access_level !== "string") return { value: null, error: `scope_rules[${index}]에 selector_type · value · access_level(문자열)이 필요합니다` };
    out.scope_rules = scope.map((rule: Record<string, unknown>) => ({ include_subdomains: false, source_reference: "", ...rule }));
  }
  const actions = out.action_rules;
  if (actions !== undefined) {
    if (!Array.isArray(actions)) return { value: null, error: "action_rules는 배열이어야 합니다" };
    for (const [index, rule] of actions.entries()) if (!isObject(rule) || typeof rule.action !== "string" || !DECISIONS.includes(rule.decision as string)) return { value: null, error: `action_rules[${index}]에 action(문자열)과 decision(${DECISIONS.join(" · ")})이 필요합니다` };
  }
  for (const key of ["operational_limits", "credential_policy", "data_policy", "approval_policy"] as const) if (key in out && !isObject(out[key])) return { value: null, error: `${key}는 객체여야 합니다` };
  if (out.impact_policy != null && !isObject(out.impact_policy)) return { value: null, error: "impact_policy는 객체이거나 null이어야 합니다" };
  if ("required_protections" in out && (!Array.isArray(out.required_protections) || out.required_protections.some((item) => typeof item !== "string"))) return { value: null, error: "required_protections는 문자열 배열이어야 합니다" };
  for (const key of ["stop_conditions", "test_cases", "exceptions"] as const) if (key in out && !Array.isArray(out[key])) return { value: null, error: `${key}는 배열이어야 합니다` };
  if (Array.isArray(out.stop_conditions) && out.stop_conditions.some((item) => typeof item !== "string")) return { value: null, error: "stop_conditions는 문자열 배열이어야 합니다" };
  return { value: out as Partial<Policy>, error: "" };
}
