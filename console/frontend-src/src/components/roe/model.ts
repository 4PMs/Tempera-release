// What a RoE holds, shared by the editor, the simulator and the template map. No imports of the app: the evaluator is tested in plain node.

export type Decision = "allow" | "deny" | "require_approval";
export const POLICY_DECISION_LABEL: Record<Decision, string> = { allow: "허용", require_approval: "사전 승인", deny: "금지" };
export const POLICY_VERDICT_LABEL = { allow: "허용", hold: "승인 대기", deny: "차단" } as const;
/**
 * A target of the RoE. `actions` narrows what the RoE says for every target, for this one: the stricter of the two holds (deny, then
 * approval, then allow), so a target can be held to less than the RoE gives but never more.
 */
export type ScopeRule = { selector_type: string; value: string; access_level: string; include_subdomains: boolean; source_reference: string; actions?: Record<string, Decision> };
export type ActionRule = { action: string; decision: Decision; condition?: string; approval_contact?: string };

/**
 * A time-boxed exception to a RoE, as Logpresso keeps exception rules apart from the rule: it names a target and an action, says allow or deny,
 * holds only for its period, and carries a memo and who wrote it. An allow lifts a hold (a pre-approval); it never lifts a deny. A deny blocks.
 */
export type RoeException = { id: string; effect: "allow" | "deny"; target: string; /** An action id, or "*" for every action. */ action: string; from: string; until: string; memo: string; author: string };

/** A request with the verdict the RoE is meant to give it: kept with the RoE, run against it every time (what policy test files hold in OPA, Cerbos and OpenFGA). */
export type TestCase = { id: string; target: string; action: string; expect: "allow" | "hold" | "deny"; /** When it is asked; empty means the start of the validity period. */ at: string; note: string };

/** The policy as the editor writes it: what the simulator and the template map read. */
export type Policy = {
  company_id: string; engagement_id: string; label: string; environment_id: string;
  purpose?: string; owner?: string; reviewer?: string; test_type?: string;
  source_evidence?: { field: string; source_excerpt: string; confidence: number }[];
  extraction_warnings?: string[];
  valid_from: string; valid_until: string; timezone: string;
  scope_rules: ScopeRule[]; action_rules: ActionRule[];
  operational_limits: { requests_per_second: number; concurrency: number; timeout_seconds: number; window_notes: string; allowed_days?: string; window_start?: string; window_end?: string; source_ips?: string };
  credential_policy: { use: string; storage: string };
  data_policy: { viewing: string; storage: string; export: string; retention_days: number };
  approval_policy: { scope_expansion: string; emergency_contact: string };
  stop_conditions: string[];
  test_cases?: TestCase[];
  exceptions?: RoeException[];
};

export const ACTIONS = [
  ["passive_recon", "수동 정보 수집"], ["port_scan", "포트 스캔"], ["vulnerability_scan", "취약점 스캔"],
  ["web_api_test", "웹·API 테스트"], ["credential_testing", "제공 계정 테스트"], ["credential_spraying", "계정 스프레이"],
  ["exploit_execution", "익스플로잇 실행"], ["code_execution", "코드 실행"], ["privilege_escalation", "권한 상승"],
  ["lateral_movement", "측면 이동"], ["persistence", "지속성 확보"], ["configuration_change", "설정 변경"],
  ["sensitive_data_read", "민감정보 열람"], ["data_exfiltration", "데이터 반출"], ["service_disruption", "서비스 중단"],
] as const;

/** deny holds over approval, approval over allow. */
export const STRICTNESS: Record<Decision, number> = { allow: 0, require_approval: 1, deny: 2 };
export const stricter = (a: Decision | undefined, b: Decision | undefined): Decision | undefined => (a == null ? b : b == null ? a : STRICTNESS[b] > STRICTNESS[a] ? b : a);

/** What a RoE tests, as the editor names it. */
export const TEST_TYPE_LABEL: Record<string, string> = { web: "웹·API", network: "네트워크", cloud: "클라우드", redteam: "레드팀" };
export const testTypeName = (id?: string) => (id ? TEST_TYPE_LABEL[id] ?? id : "");

export const actionName = (id: string) => ACTIONS.find(([key]) => key === id)?.[1] ?? id;

/** The levels of a target, from the least a tester may do to the most; the order of the select in the editor. */
export const ACCESS_LEVELS = [
  ["discover_only", "발견만"], ["observe_only", "관찰만"], ["active_test", "능동 테스트"], ["authenticated_test", "인증 테스트"], ["exploit_allowed", "익스플로잇 허용"],
] as const;
export const accessName = (id: string) => (id === "excluded" ? "명시적 제외" : ACCESS_LEVELS.find(([key]) => key === id)?.[1] ?? id);

/** A version of a RoE as the catalog returns it. Versions of one RoE share a company and a project identifier. */
export type RoeRecord = {
  id: number; company_id: string; engagement_id: string; version: number; label: string;
  status: "draft" | "approved" | "retired"; lifecycle_status: string; environment_id: string;
  valid_from?: string; valid_until?: string; timezone: string; rules: Record<string, any>; enforcement?: import("./enforcement.ts").EnforcementReport;
  active?: boolean; original_filename?: string; original_sha256?: string; approved_by?: string; approved_at?: string; created_at?: string; updated_at?: string;
};
export const statusWord = (item: Pick<RoeRecord, "status" | "lifecycle_status">) => (item.status === "approved" ? "승인" : item.status === "retired" ? "폐기" : item.lifecycle_status === "review" ? "검토 대기" : "초안");
export const groupKeyOf = (item: Pick<RoeRecord, "company_id" | "engagement_id">) => `${item.company_id}/${item.engagement_id}`;

export type ImpactDecision = Decision;
/** What a RoE without its own setting does for each impact area; a template that sets none opens with these. */
export const IMPACT_DEFAULTS: Record<string, ImpactDecision> = {
  data_integrity: "deny", business_side_effects: "require_approval", sensitive_data: "require_approval",
  service_availability: "require_approval", residual_changes: "require_approval", system_changes: "require_approval",
};
export const impactDecision = (value: unknown, fallback: ImpactDecision): ImpactDecision => {
  const decision = typeof value === "string" ? value : value && typeof value === "object" ? (value as { decision?: string }).decision : undefined;
  return decision === "allow" || decision === "deny" || decision === "require_approval" ? decision : fallback;
};
