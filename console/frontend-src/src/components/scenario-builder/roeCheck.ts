/**
 * A scenario is checked against the engagement's approved rules of engagement (RoE), the same rules the Run is held to: each step is turned into the RoE
 * actions it takes, and each action has the decision the RoE gave it. A step the RoE denies cannot run; one it asks to be approved first is flagged.
 * Pure functions, no React.
 */
export type Decision = "allow" | "deny" | "require_approval";
export type RoeRecord = {
  id: number; label: string; version: number; status: string; environment_id?: string; valid_from?: string; valid_until?: string;
  rules?: { action_rules?: Array<{ action: string; decision: Decision }>; environment_id?: string; valid_from?: string; valid_until?: string };
};
export type RoeStep = { id: string; technique_id?: string; phase?: string; impact?: string };
export type RoeProblem = { code: "roe-deny" | "roe-approval" | "roe-missing"; level: "error" | "warning"; stepId?: string; message: string; fixes?: undefined };

/** The RoE's own names for what a Run may do (the same list its page edits). */
export const ACTION_LABEL: Record<string, string> = {
  passive_recon: "수동 정보 수집", port_scan: "포트 스캔", vulnerability_scan: "취약점 스캔", web_api_test: "웹·API 테스트", credential_testing: "제공 계정 테스트", credential_spraying: "계정 스프레이",
  exploit_execution: "익스플로잇 실행", code_execution: "코드 실행", privilege_escalation: "권한 상승", lateral_movement: "측면 이동", persistence: "지속성 확보", configuration_change: "설정 변경",
  sensitive_data_read: "민감정보 열람", data_exfiltration: "데이터 반출", service_disruption: "서비스 중단",
};

/** What a step does, in the RoE's terms: from the technique, the tactic it is in and how much it changes the target. */
export function stepActions(step: RoeStep): string[] {
  const id = step.technique_id ?? "";
  const out = new Set<string>(["web_api_test"]);
  if (/sql|nosql|ldap|xxe|ssrf|xss|deserial|command|traversal|zip|upload|template|injection|pollution/.test(id)) out.add("exploit_execution");
  if (/command|deserial|upload|template|rce|xxe/.test(id)) out.add("code_execution");
  if (/jwt|credential|password|recover|replay|secret|token/.test(id)) out.add("credential_testing");
  if (/brute|spray|stuffing/.test(id)) out.add("credential_spraying");
  if (/authoriz|bola|idor|privilege|mass/.test(id) || step.phase === "Privilege Escalation") out.add("privilege_escalation");
  if (step.phase === "Lateral Movement") out.add("lateral_movement");
  if (step.phase === "Persistence") out.add("persistence");
  if (step.phase === "Exfiltration") out.add("data_exfiltration");
  if (step.phase === "Collection" || /disclosure|exposed/.test(id)) out.add("sensitive_data_read");
  if (step.phase === "Discovery") out.add("vulnerability_scan");
  if (step.impact === "disrupt") out.add("service_disruption");
  if (step.impact === "write") out.add("configuration_change");
  return [...out];
}

/** The RoE a scenario is held to: the newest approved one for the environment that is in force. */
export function pickRoe(roes: RoeRecord[], environment: string, now = new Date()): RoeRecord | undefined {
  const inForce = (roe: RoeRecord) => {
    const from = roe.valid_from ?? roe.rules?.valid_from;
    const until = roe.valid_until ?? roe.rules?.valid_until;
    return (!from || new Date(from) <= now) && (!until || new Date(until) >= now);
  };
  return roes
    .filter((roe) => roe.status === "approved" && (roe.environment_id ?? roe.rules?.environment_id) === environment && inForce(roe))
    .sort((a, b) => b.version - a.version || b.id - a.id)[0];
}

const RANK: Record<Decision, number> = { allow: 0, require_approval: 1, deny: 2 };
export function decisionOf(roe: RoeRecord | undefined, action: string): Decision {
  return roe?.rules?.action_rules?.find((rule) => rule.action === action)?.decision ?? "require_approval";
}

/** The worst decision a step meets, and the actions behind it. */
export function stepVerdict(step: RoeStep, roe: RoeRecord | undefined): { decision: Decision; actions: Array<{ action: string; decision: Decision }> } {
  const actions = stepActions(step).map((action) => ({ action, decision: decisionOf(roe, action) }));
  const decision = actions.reduce<Decision>((worst, item) => (RANK[item.decision] > RANK[worst] ? item.decision : worst), "allow");
  return { decision, actions };
}

export function checkRoe(steps: RoeStep[], roe: RoeRecord | undefined): RoeProblem[] {
  if (!roe) return steps.length ? [{ code: "roe-missing", level: "warning", message: "승인된 RoE가 없습니다. 실행 전에 이 환경의 RoE를 승인해야 합니다" }] : [];
  const out: RoeProblem[] = [];
  steps.forEach((step, index) => {
    const { actions } = stepVerdict(step, roe);
    const denied = actions.filter((item) => item.decision === "deny").map((item) => ACTION_LABEL[item.action] ?? item.action);
    const approval = actions.filter((item) => item.decision === "require_approval").map((item) => ACTION_LABEL[item.action] ?? item.action);
    if (denied.length) out.push({ code: "roe-deny", level: "error", stepId: step.id, message: `${index + 1}. RoE가 금지한 행위입니다: ${denied.join(", ")}` });
    else if (approval.length) out.push({ code: "roe-approval", level: "warning", stepId: step.id, message: `${index + 1}. 실행 전 사전 승인이 필요합니다: ${approval.join(", ")}` });
  });
  return out;
}
