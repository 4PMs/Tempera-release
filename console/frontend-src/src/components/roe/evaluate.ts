import { ACCESS_LEVELS, actionName, accessName, stricter, type Policy, type RoeException, type ScopeRule, type TestCase } from "./model.ts";

export type Verdict = "allow" | "hold" | "deny";
/** pass: the check let the request on. hit: the check decided (deny, hold or allow). skip: an earlier check already denied. info: read, decides nothing. */
export type Outcome = "pass" | "hit" | "skip" | "info";
export type TraceStep = { id: string; check: string; outcome: Outcome; verdict?: Verdict; detail: string; ref?: string };
export type Evaluation = { verdict: Verdict; applied: string; steps: TraceStep[] };
export type Request = { target: string; action: string; at: Date };

/** The lowest level of a target an action needs (an index of ACCESS_LEVELS): looking is not testing, testing is not exploiting. */
export const REQUIRED_LEVEL: Record<string, number> = {
  passive_recon: 0, port_scan: 2, vulnerability_scan: 2, web_api_test: 2,
  credential_testing: 3, credential_spraying: 3, sensitive_data_read: 3,
  exploit_execution: 4, code_execution: 4, privilege_escalation: 4, lateral_movement: 4, persistence: 4,
  configuration_change: 4, data_exfiltration: 4, service_disruption: 4,
};

type Parsed = { host: string; ip: number | null; path: string };

const ipv4 = (text: string): number | null => {
  const parts = text.split(".");
  if (parts.length !== 4 || parts.some((part) => !/^\d{1,3}$/.test(part) || Number(part) > 255)) return null;
  return parts.reduce((sum, part) => sum * 256 + Number(part), 0);
};

/** A target as typed: an address, a host, a URL with or without a port. */
export function parseTarget(input: string): Parsed | null {
  let text = input.trim().toLowerCase();
  if (!text) return null;
  text = text.replace(/^[a-z][a-z0-9+.-]*:\/\//, "");
  const slash = text.indexOf("/");
  const path = slash >= 0 ? text.slice(slash) : "";
  let host = slash >= 0 ? text.slice(0, slash) : text;
  host = host.replace(/^[^@]*@/, "").replace(/:\d+$/, "").replace(/\.$/, "");
  if (!host || !/^[a-z0-9.*-]+$/.test(host)) return null;
  return { host, ip: ipv4(host), path };
}

function inCidr(ip: number, cidr: string): boolean {
  const [base, bits] = cidr.split("/");
  const start = ipv4(base ?? "");
  const length = Number(bits);
  if (start == null || !Number.isInteger(length) || length < 0 || length > 32) return false;
  const size = 2 ** (32 - length);
  return ip >= Math.floor(start / size) * size && ip < Math.floor(start / size) * size + size;
}

/** Whether a rule names the target; the reason is what the trace says when it does. */
export function matches(rule: ScopeRule, target: Parsed): string | null {
  const value = rule.value.trim().toLowerCase();
  if (!value) return null;
  switch (rule.selector_type) {
    case "ip": return target.ip != null && ipv4(value) === target.ip ? `IP ${value}` : null;
    case "cidr": return target.ip != null && inCidr(target.ip, value) ? `CIDR ${value}` : null;
    case "url": case "api": {
      const parsed = parseTarget(value);
      if (!parsed) return null;
      const sameHost = parsed.host === target.host || (rule.include_subdomains && target.host.endsWith(`.${parsed.host}`));
      return sameHost && (!parsed.path || target.path.startsWith(parsed.path)) ? `${rule.selector_type.toUpperCase()} ${value}` : null;
    }
    case "domain": {
      if (target.ip != null) return null;
      const bare = value.replace(/^\*\./, "");
      if (target.host === bare) return `${value}`;
      if ((rule.include_subdomains || value.startsWith("*.")) && target.host.endsWith(`.${bare}`)) return `${value} (하위 도메인 포함)`;
      return null;
    }
    default: return target.host === value ? value : null;
  }
}

/** A target as an exception names it: a host, an address or a range, with its subdomains. */
const exceptionRule = (value: string): ScopeRule => ({ selector_type: /^\d+(\.\d+){3}\/\d+$/.test(value) ? "cidr" : /^\d+(\.\d+){3}$/.test(value) ? "ip" : "domain", value, access_level: "active_test", include_subdomains: true, source_reference: "" });

/** The exceptions that name this request and are in force at that moment. */
export function activeExceptions(policy: Policy, target: string, action: string, at: Date): RoeException[] {
  const parsed = parseTarget(target);
  if (!parsed) return [];
  return (policy.exceptions ?? []).filter((item) => {
    const from = new Date(item.from).getTime();
    const until = new Date(item.until).getTime();
    return item.target.trim() && (item.action === "*" || item.action === action) && !Number.isNaN(from) && !Number.isNaN(until) && at.getTime() >= from && at.getTime() <= until && matches(exceptionRule(item.target.trim()), parsed) != null;
  });
}

const rank = (level: string) => ACCESS_LEVELS.findIndex(([key]) => key === level);
const ref = (rule: ScopeRule) => rule.source_reference || undefined;

/** One request against one policy: every check in order, the way the gate reads it. Missing or unreadable input is a deny. */
export function evaluate(policy: Policy, request: Request): Evaluation {
  const steps: TraceStep[] = [];
  let verdict: Verdict | null = null;
  let applied = "";
  let hold = "";
  const settle = (next: Verdict, by: string) => { if (verdict == null) { verdict = next; applied = by; } };
  // A check after the one that decided is listed but not run, as the gate stops at the first deny.
  let already = false;
  const step = (id: string, check: string, outcome: Outcome, detail: string, extra: Partial<TraceStep> = {}) => {
    steps.push(already ? { id, check, outcome: "skip", detail: "앞 단계에서 이미 결정됨" } : { id, check, outcome, detail, ...extra });
  };

  // 1. the request itself
  const target = parseTarget(request.target);
  if (!target) {
    settle("deny", "대상을 읽지 못함");
    steps.push({ id: "input", check: "입력", outcome: "hit", verdict: "deny", detail: "대상을 주소·호스트·URL로 읽을 수 없어 차단합니다" });
  } else {
    steps.push({ id: "input", check: "입력", outcome: "pass", detail: `${target.host}${target.ip != null ? " (IP)" : ""}${target.path}` });
  }

  already = verdict != null;
  // 2. the period the RoE is valid
  const from = policy.valid_from ? new Date(policy.valid_from).getTime() : NaN;
  const until = policy.valid_until ? new Date(policy.valid_until).getTime() : NaN;
  const at = request.at.getTime();
  if (Number.isNaN(from) || Number.isNaN(until)) {
    settle("deny", "유효 기간 없음");
    step("period", "유효 기간", "hit", "시작 또는 종료 시각이 없어 차단합니다", { verdict: "deny" });
  } else if (at < from || at > until) {
    settle("deny", at < from ? "유효 기간 전" : "유효 기간 후");
    step("period", "유효 기간", "hit", `${policy.valid_from} ~ ${policy.valid_until} 밖입니다`, { verdict: "deny" });
  } else {
    step("period", "유효 기간", "pass", `${policy.valid_from} ~ ${policy.valid_until} 안입니다`);
  }

  already = verdict != null;
  // 3. the deny list overrides every include
  const excluded = target ? policy.scope_rules.find((rule) => rule.access_level === "excluded" && matches(rule, target)) : undefined;
  if (excluded && target) {
    const why = matches(excluded, target)!;
    settle("deny", `제외 대상 ${why}`);
    step("deny-list", "제외 대상", "hit", `${why}: 허용 대상보다 먼저 적용됩니다`, { verdict: "deny", ref: ref(excluded) });
  } else {
    step("deny-list", "제외 대상", "pass", "제외 목록에 없습니다");
  }

  already = verdict != null;
  // 4. a target the RoE allows; nothing named means no
  const included = target ? policy.scope_rules.find((rule) => rule.access_level !== "excluded" && matches(rule, target)) : undefined;
  if (included && target) {
    step("scope", "허용 대상", "pass", `${matches(included, target)} · ${accessName(included.access_level)}`, { ref: ref(included) });
  } else {
    settle("deny", "허용 대상에 없음");
    step("scope", "허용 대상", "hit", "허용 대상에 없어 기본값으로 차단합니다", { verdict: "deny" });
  }

  already = verdict != null;
  // 5. what the level of that target allows
  const needed = REQUIRED_LEVEL[request.action];
  if (included && needed != null && rank(included.access_level) < needed) {
    settle("deny", `허용 수준 부족 · ${accessName(included.access_level)}`);
    step("level", "허용 수준", "hit", `${actionName(request.action)}에는 ${accessName(ACCESS_LEVELS[needed][0])} 이상이 필요합니다`, { verdict: "deny", ref: ref(included) });
  } else {
    step("level", "허용 수준", "pass", included ? `${accessName(included.access_level)}로 충분합니다` : "허용 대상이 없습니다");
  }

  already = verdict != null;
  // 6. the rule for the action
  const given = policy.action_rules.find((item) => item.action === request.action);
  // the target's own rule can only hold the action to less than the RoE gives
  const own = included?.actions?.[request.action];
  const decision = stricter(given?.decision, own);
  const rule = decision ? { action: request.action, decision } : undefined;
  const narrowed = given && own && decision !== given.decision ? " (대상별 규칙)" : "";
  if (!rule) {
    settle("deny", "행위 규칙 없음");
    step("action", "행위 규칙", "hit", `${actionName(request.action)} · 규칙이 없어 기본값으로 차단합니다`, { verdict: "deny" });
  } else if (rule.decision === "deny") {
    settle("deny", `금지 행위 · ${actionName(request.action)}${narrowed}`);
    step("action", "행위 규칙", "hit", `${actionName(request.action)} · 금지${narrowed}`, { verdict: "deny" });
  } else if (rule.decision === "require_approval") {
    hold = `사전 승인 · ${actionName(request.action)}${narrowed}`;
    step("action", "행위 규칙", "hit", `${actionName(request.action)} · 사전 승인 필요${narrowed}`, { verdict: "hold" });
  } else {
    step("action", "행위 규칙", "pass", `${actionName(request.action)} · 허용`);
  }

  // 7. an exception that is in force: a deny blocks, an allow lifts a hold and nothing else
  already = verdict != null;
  const exceptions = activeExceptions(policy, request.target, request.action, request.at);
  const blocking = exceptions.find((item) => item.effect === "deny");
  const lifting = exceptions.find((item) => item.effect === "allow");
  let lifted = "";
  if (blocking) {
    settle("deny", `예외 · 임시 차단${blocking.memo ? ` · ${blocking.memo}` : ""}`);
    step("exception", "예외 규칙", "hit", `${blocking.target} · ${blocking.until}까지 차단${blocking.memo ? ` · ${blocking.memo}` : ""}`, { verdict: "deny", ref: blocking.author || undefined });
  } else if (lifting && hold) {
    hold = "";
    lifted = `예외 승인 · ${lifting.target}${lifting.memo ? ` · ${lifting.memo}` : ""}`;
    step("exception", "예외 규칙", "pass", `${lifting.target} · ${lifting.until}까지 승인을 대신합니다${lifting.memo ? ` · ${lifting.memo}` : ""}`, { ref: lifting.author || undefined });
  } else if (lifting) {
    step("exception", "예외 규칙", "pass", "승인이 필요하지 않은 요청이라 예외가 쓰이지 않았습니다");
  } else {
    step("exception", "예외 규칙", "pass", exceptions.length === 0 && (policy.exceptions ?? []).length > 0 ? "유효한 예외가 없습니다" : "예외 없음");
  }

  // 8. the limits ride along; they decide nothing here
  const limits = policy.operational_limits;
  steps.push({ id: "limits", check: "운영 제한", outcome: "info", detail: `초당 ${limits.requests_per_second}회 · 동시 ${limits.concurrency}개 · 타임아웃 ${limits.timeout_seconds}초${limits.window_notes ? ` · ${limits.window_notes}` : ""}` });

  if (verdict == null && hold) { verdict = "hold"; applied = hold; }
  if (verdict == null) { verdict = "allow"; applied = lifted || (included ? `허용 대상 ${matches(included, target!)} · ${actionName(request.action)} 허용` : "허용"); }
  return { verdict, applied, steps };
}

export type TestResult = { test: TestCase; got: Verdict; passed: boolean; evaluation: Evaluation };

/** Every test case of a RoE, asked of that RoE. A case without a time is asked at the start of the validity period, so it does not go stale when the period ends. */
export function runTests(policy: Policy): TestResult[] {
  return (policy.test_cases ?? []).map((test) => {
    const at = new Date(test.at || policy.valid_from || Date.now());
    const evaluation = evaluate(policy, { target: test.target, action: test.action, at });
    return { test, got: evaluation.verdict, passed: evaluation.verdict === test.expect, evaluation };
  });
}
