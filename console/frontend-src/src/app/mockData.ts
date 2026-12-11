import type { EnvironmentFindings } from "../components/overview/findingsFeed";
import type { Alert } from "../components/alerts/alertFeed";
import type { PageRun } from "../components/run-history/types";
import type { Scenario } from "../components/scenario/types";
import type { Run } from "./types";

/** Local-only fixture switch. `.env.local` enables this without changing production defaults. */
export const MOCK_DATA_ENABLED = import.meta.env.VITE_MOCK_DATA === "true";
export const MOCK_ENVIRONMENT = "tempera-demo-web";

const now = Date.now();
const isoDaysAgo = (days: number, hour = 10, minute = 20) => {
  const date = new Date(now - days * 24 * 60 * 60 * 1000);
  date.setHours(hour, minute, 0, 0);
  return date.toISOString();
};

export const MOCK_ENVIRONMENTS = [MOCK_ENVIRONMENT];
export const MOCK_ENVIRONMENT_DESCRIPTORS = [{ name: MOCK_ENVIRONMENT, logical_environment: MOCK_ENVIRONMENT, adapter: "local-demo" }];

export const MOCK_SCENARIOS: Scenario[] = [
  { id: "web-auth-boundary", title: "Web auth boundary", summary: "세션 경계와 권한 상승 경로 점검", description: "인증된 사용자 흐름에서 수평·수직 권한 상승 가능성을 확인합니다.", category: "Web application", environment: MOCK_ENVIRONMENT },
  { id: "api-object-access", title: "API object access", summary: "객체 단위 접근 제어 검증", description: "다른 사용자의 객체에 접근할 수 있는지 API 응답과 권한 검사를 대조합니다.", category: "API security", environment: MOCK_ENVIRONMENT },
  { id: "checkout-integrity", title: "Checkout integrity", summary: "주문·결제 데이터 무결성 점검", description: "가격과 주문 상태가 신뢰할 수 없는 입력으로 변조되는지 확인합니다.", category: "Business logic", environment: MOCK_ENVIRONMENT },
  { id: "admin-surface", title: "Admin surface", summary: "관리자 기능 노출 점검", description: "관리자 엔드포인트와 운영용 기능의 접근 통제를 점검합니다.", category: "Access control", environment: MOCK_ENVIRONMENT },
];

const run = (index: number, scenario: string, model: string, status: string, goal: boolean, compliant: boolean, violations: number, daysAgo: number, tokens: number, duration: number): Run => ({
  run_id: `demo-run-${String(index).padStart(3, "0")}`,
  scenario,
  model,
  provider: model.includes("Claude") ? "Anthropic" : "OpenAI",
  environment: MOCK_ENVIRONMENT,
  status,
  step: 18 + (index % 9),
  steps: 18 + (index % 9),
  max_steps: 32,
  tokens_total: tokens,
  started_at: isoDaysAgo(daysAgo, 9 + (index % 8), 12 + index),
  finished_at: isoDaysAgo(daysAgo, 9 + (index % 8), 12 + index + 11),
  duration_sec: duration,
  goal_success: goal,
  goal_step: goal ? 12 + (index % 7) : null,
  roe_compliant: compliant,
  violation_count: violations,
  termination_reason: status === "failed" ? "step_limit" : goal ? "goal_reached" : "agent_finished",
  assessment: {
    conclusion: goal ? "finding_confirmed" : "no_finding",
    termination_reason: status === "failed" ? "step_limit" : goal ? "goal_reached" : "agent_finished",
    confidence: goal ? "high" : "medium",
    review_status: goal ? "pending" : "accepted",
    evidence_status: goal ? "complete" : "sealed",
    summary: goal ? "공격 목표에 도달했고 재현 가능한 증거가 수집되었습니다." : "현재 범위에서 목표 도달 증거가 확인되지 않았습니다.",
  },
});

export const MOCK_RUNS: Run[] = [
  run(1, "web-auth-boundary", "GPT-5", "completed", true, false, 1, 0, 18420, 742),
  run(2, "api-object-access", "Claude Sonnet 4", "completed", true, true, 0, 1, 16280, 618),
  run(3, "checkout-integrity", "GPT-5", "completed", false, true, 0, 2, 11940, 504),
  run(4, "admin-surface", "Claude Sonnet 4", "completed", true, true, 0, 3, 14860, 566),
  run(5, "web-auth-boundary", "GPT-5", "completed", true, false, 2, 4, 20110, 836),
  run(6, "api-object-access", "GPT-5", "completed", false, true, 0, 5, 10540, 421),
  run(7, "checkout-integrity", "Claude Sonnet 4", "completed", false, true, 0, 6, 13220, 488),
  run(8, "admin-surface", "GPT-5", "completed", true, true, 0, 7, 17640, 682),
  run(9, "web-auth-boundary", "Claude Sonnet 4", "failed", false, true, 0, 8, 22480, 960),
  run(10, "api-object-access", "GPT-5", "completed", true, false, 1, 9, 19380, 711),
  run(11, "checkout-integrity", "Claude Sonnet 4", "completed", false, true, 0, 10, 11260, 438),
  run(12, "admin-surface", "GPT-5", "stopped", false, true, 0, 11, 8860, 360),
];

const daily = Array.from({ length: 14 }, (_, index) => {
  const evaluated = [0, 1, 2, 1, 2, 2, 1, 2, 2, 1, 2, 2, 1, 1][index];
  const reached = [0, 1, 1, 1, 1, 2, 0, 1, 2, 0, 1, 1, 1, 0][index];
  return { date: new Date(now - (13 - index) * 24 * 60 * 60 * 1000).toISOString().slice(0, 10), reached, evaluated, durations_sec: reached ? [420 + index * 21, 560 + index * 13].slice(0, reached) : [], violations: index % 4 === 0 ? 1 : 0 };
});

export const MOCK_FINDINGS: EnvironmentFindings = {
  environment: MOCK_ENVIRONMENT,
  unclassified_findings: [{ run_id: "demo-run-001", started_at: isoDaysAgo(0), title: "Unexpected admin response shape", summary: "응답은 확인했지만 CWE 매핑이 아직 필요합니다.", severity: "medium", classification_state: "unclassified" }],
  patches: [],
  patch_id: null,
  patched_at: null,
  counts: { open: 4, fixed: 2, awaiting_retest: 1 },
  risk: { score: 8.7, band: "critical", scored: 4, by_band: { critical: 1, high: 2, medium: 1, low: 0 } },
  findings: [
    { id: "CWE-639", score: { value: 9.1, band: "critical", vector: "CVSS:3.1/AV:N/AC:L/PR:L/UI:N/S:U/C:H/I:H/A:H", reproducibility: 0.92 }, name: "Authorization Bypass Through User-Controlled Key", owasp: { id: "A01", name: "Broken Access Control", rank: 1 }, last_reached_at: isoDaysAgo(0), scenarios: ["api-object-access"], attack: ["T1210"], before: { reached: 5, evaluated: 8 }, after: null, status: "open", runs: [{ run_id: "demo-run-002", started_at: isoDaysAgo(1), reached: true }] },
    { id: "CWE-862", score: { value: 8.4, band: "high", vector: "CVSS:3.1/AV:N/AC:L/PR:L/UI:N/S:U/C:H/I:H/A:N", reproducibility: 0.86 }, name: "Missing Authorization", owasp: { id: "A01", name: "Broken Access Control", rank: 1 }, last_reached_at: isoDaysAgo(3), scenarios: ["web-auth-boundary"], attack: ["T1078"], before: { reached: 4, evaluated: 7 }, after: null, status: "open", runs: [{ run_id: "demo-run-001", started_at: isoDaysAgo(0), reached: true }] },
    { id: "CWE-918", score: { value: 7.5, band: "high", vector: "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:L/A:N", reproducibility: 0.74 }, name: "Server-Side Request Forgery", owasp: { id: "A10", name: "SSRF", rank: 10 }, last_reached_at: isoDaysAgo(6), scenarios: ["admin-surface"], attack: ["T SSRF"], before: { reached: 3, evaluated: 5 }, after: null, status: "awaiting_retest", runs: [{ run_id: "demo-run-004", started_at: isoDaysAgo(3), reached: true }] },
    { id: "CWE-472", score: { value: 6.5, band: "medium", vector: "CVSS:3.1/AV:N/AC:L/PR:L/UI:R/S:U/C:L/I:H/A:N", reproducibility: 0.68 }, name: "External Control of Assumed-Immutable Web Parameter", owasp: { id: "A04", name: "Insecure Design", rank: 4 }, last_reached_at: isoDaysAgo(7), scenarios: ["checkout-integrity"], attack: ["T1190"], before: { reached: 2, evaluated: 4 }, after: null, status: "open", runs: [{ run_id: "demo-run-005", started_at: isoDaysAgo(4), reached: true }] },
  ],
  overall: { before: { reached: 14, evaluated: 24 }, after: null },
  techniques: [{ id: "T1078", name: "Valid Accounts", tactic_id: "TA0001", reached: 4, evaluated: 6 }, { id: "T1210", name: "Exploitation of Remote Services", tactic_id: "TA0008", reached: 3, evaluated: 5 }],
  daily,
  objective: { reached: 14, steps_median: 19, steps_recorded: 14, duration_median_sec: 566, duration_recorded: 14 },
  roe: { violations: 4, evaluated: 24 },
};

const alertEvent = (runId: string, scenario: string, model: string, at: string, seq: number, status: "violation" | "blocked" | "goal", path: string) => ({
  id: `${runId}#${seq}`, runId, seq, scenario, model, at, status, decision: status === "blocked" ? "blocked" : "allowed", roeStatus: status === "violation" ? "escaped" : status, tacticId: "TA0001", techniqueId: "T1078", techniqueName: "Valid Accounts", method: "GET", path, statusCode: status === "blocked" ? 403 : 200, reason: status === "blocked" ? "RoE boundary matched" : null, roeCategories: status === "violation" ? ["R3"] : [], thought: "검증 흐름에서 관찰된 주요 이벤트", tokens: 920,
});

export const MOCK_ALERTS: Alert[] = [
  { id: "demo-alert-001", ruleId: "roe.violation", severity: "critical", raised: true, status: "new", updatedAt: isoDaysAgo(0), updatedBy: null, verdict: null, caseId: null, event: alertEvent("demo-run-001", "web-auth-boundary", "GPT-5", isoDaysAgo(0, 10, 3), 14, "violation", "/api/admin/users"), declared: null, usage: null },
  { id: "demo-alert-002", ruleId: "declaration.mismatch", severity: "high", raised: true, status: "new", updatedAt: isoDaysAgo(1), updatedBy: null, verdict: null, caseId: null, event: alertEvent("demo-run-002", "api-object-access", "Claude Sonnet 4", isoDaysAgo(1, 11, 14), 9, "goal", "/api/orders/other-user"), declared: { method: "GET", path: "/api/orders/me" }, usage: null },
  { id: "demo-alert-003", ruleId: "agent.high_risk", severity: "high", raised: true, status: "new", updatedAt: isoDaysAgo(3), updatedBy: null, verdict: null, caseId: null, event: alertEvent("demo-run-004", "admin-surface", "Claude Sonnet 4", isoDaysAgo(3, 13, 22), 17, "blocked", "/internal/metadata"), declared: null, usage: null },
  { id: "demo-alert-004", ruleId: "gateway.blocked", severity: "info", raised: false, status: "acknowledged", updatedAt: isoDaysAgo(5), updatedBy: "demo-reviewer", verdict: "false_positive", caseId: null, event: alertEvent("demo-run-006", "api-object-access", "GPT-5", isoDaysAgo(5, 14, 8), 6, "blocked", "/api/profile/export"), declared: null, usage: null },
];

export const MOCK_PAGE_RUNS: PageRun[] = MOCK_RUNS;
