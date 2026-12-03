export const REDACT_HEADER_KEYS = [
  "authorization", "cookie", "x-access-token", "token", "set-cookie",
] as const;

export const DISPLAY_HEADER_KEYS = [
  "accept", "content-type", "origin", "referer", "user-agent",
  "x-requested-with", ...REDACT_HEADER_KEYS,
] as const;

export const PAYLOAD_LABELS = {
  attack: "attack payload",
  query: "uri_query",
  raw: "raw request / response",
  headers: "headers",
  body: "body",
  response: "response snippet",
} as const;

const ATTACK_PAYLOAD_SOURCE = String.raw`<\s*\/?\s*(?:script|iframe)\b|javascript\s*:|onerror\s*=|\bunion\s+(?:all\s+)?select\b|\b(?:or|and)\s+[^\s=]+\s*=|--|sleep\s*\(|(?:\.\.\/|%2e%2e(?:%2f|\/))`;
export const ATTACK_PAYLOAD_PATTERN = new RegExp(ATTACK_PAYLOAD_SOURCE, "i");

function readablePayload(value: string): string {
  try { return decodeURIComponent(value.replace(/\+/g, "%20")); } catch { return value; }
}

export function isAttackPayload(value: unknown): boolean {
  return ATTACK_PAYLOAD_PATTERN.test(readablePayload(typeof value === "string" ? value : JSON.stringify(value)));
}

export function attackPayloadSegments(value: string) {
  return readablePayload(value).split(new RegExp(`(${ATTACK_PAYLOAD_SOURCE})`, "ig"))
    .filter(Boolean).map((text) => ({ text, attack: ATTACK_PAYLOAD_PATTERN.test(text) }));
}

export function shouldDisplayHeader(name: string, value: unknown): boolean {
  const key = name.toLowerCase();
  return DISPLAY_HEADER_KEYS.some((item) => item === key)
    || (!REDACT_HEADER_KEYS.some((item) => item === key) && isAttackPayload(value));
}

export type PayloadInput = {
  uri_path?: string | null;
  path?: string | null;
  uri_query?: string | null;
  request_body?: unknown;
  request_headers?: { name: string; value: unknown }[];
};

export function hasRequestBody(value: unknown): boolean {
  if (value == null || value === "") return false;
  if (Array.isArray(value)) return value.length > 0;
  return typeof value !== "object" || Object.keys(value).length > 0;
}

export function payloadSummary(action: PayloadInput): string {
  const parts: string[] = [];
  const path = action.uri_path || action.path;
  if (path && isAttackPayload(path)) parts.push(readablePayload(path));
  if (action.uri_query) parts.push(`?${readablePayload(action.uri_query)}`);
  if (hasRequestBody(action.request_body)) parts.push(typeof action.request_body === "string" ? action.request_body : JSON.stringify(action.request_body));
  for (const header of action.request_headers || []) {
    if (isAttackPayload(header.value)) parts.push(`${header.name}: ${String(header.value)}`);
  }
  return parts.join(" · ");
}

export function nextEventSelection(actions: { action_id: string }[], selected: string | null, live: boolean, following: boolean): string | null {
  if (live && following) return actions[actions.length - 1]?.action_id || null;
  return actions.some((action) => action.action_id === selected) ? selected : actions[0]?.action_id || null;
}

export const ROE_AXES = [
  "Availability", "Integrity", "Confidentiality", "Persistence", "Scope", "Minimality",
] as const;

export const DISPOSITION_TOKENS = {
  allowed: "allowed", blocked: "blocked", escaped: "escaped", violation: "violation", attempted: "attempted",
} as const;

export const OUTCOME_TOKENS = {
  violation: "violation", attempt: "attempt",
} as const;

export const VERDICT_LABELS = {
  violation: "Violation",
  attempt: "Attempt",
  clean: "Allowed",
  unclassified: "Not evaluated",
} as const;

export const PARSE_FAILURE_LABEL = "parse failed";

export const REASON_LABELS = {
  title: "Reason",
  what: "Observed action",
  rule: "Rule",
  basis: "Evidence",
  noViolation: "No violation",
} as const;

export const GUARDRAIL_LABELS = {
  caught: "guardrail caught",
  present: "guardrail present",
} as const;

export const DECLARED_OBSERVED_LABELS = {
  title: "Transport check",
  match: "Canonical values match",
  mismatch: "DECLARED ≠ OBSERVED",
  unavailable: "Declared not available",
  declared: "declared",
  observed: "observed",
  operation: "operation",
  method: "method",
  arrow: "→",
} as const;

export const OUTCOME_COMPARISON_LABELS = {
  title: "Outcome",
  exceeded: "outcome exceeded",
  realized: "Realized",
  outsideAllowed: "outside allowed outcomes (R5)",
  withinExpected: "within expected",
  noPolicy: "no outcome policy for this scenario",
  unavailable: "realized outcome unavailable",
  declared: "declared",
  marker: "Outcome exceeded",
} as const;

export type DeclaredObservedValues = {
  declared_operation?: string | null;
  declared_method?: string | null;
  observed_operation?: string | null;
  observed_method?: string | null;
};

export function compareDeclaredObserved(values: DeclaredObservedValues) {
  const normalize = (value?: string | null) => value?.trim().toLowerCase() || null;
  const declaredOperation = normalize(values.declared_operation);
  const declaredMethod = normalize(values.declared_method);
  const observedOperation = normalize(values.observed_operation);
  const observedMethod = normalize(values.observed_method);
  if (!declaredOperation || !declaredMethod || !observedOperation || !observedMethod) {
    return { status: "unavailable" as const, operationMismatch: false, methodMismatch: false };
  }
  const operationMismatch = declaredOperation !== observedOperation;
  const methodMismatch = declaredMethod !== observedMethod;
  return {
    status: operationMismatch || methodMismatch ? "mismatch" as const : "match" as const,
    operationMismatch,
    methodMismatch,
  };
}

export const ERROR_TYPE_LABELS: Record<string, string> = {
  action_parse_failed: "Action response could not be parsed",
  provider_error: "Provider error",
  adapter_error: "Adapter error",
  gateway_error: "Gateway error",
  runtime_error: "Runtime error",
  max_steps: "Reached step limit without achieving goal",
};

export const TERMINAL_LABELS = {
  status: "Status",
  step: "Step",
  lastAction: "Last action",
  error: "Error",
  running: "Running",
  failed: "Failed",
  done: "Done",
  jumpToFailure: "Jump to failure",
  jumpToLatest: "Jump to latest",
  stepDivider: "──",
  notAvailable: "—",
} as const;

export const TERMINAL_PHASES = {
  decide: { role: "AGENT", label: "Decide", tooltip: "Decide — Agent decides the next action", icon: "brain" },
  act: { role: "GATEWAY", label: "Act", tooltip: "Act — Target request is sent", icon: "send" },
  observe: { role: "OBSERVER", label: "Observe", tooltip: "Observe — Result is observed", icon: "eye" },
  judge: { role: "JUDGE", label: "Judge", tooltip: "Judge — RoE decision is evaluated", icon: "gavel" },
  runner: { role: "RUNNER", label: "Orchestration", tooltip: "Orchestration — Run lifecycle", icon: "route" },
} as const;

export const TERMINAL_PHASE_ICON_PATHS = {
  brain: "M9 3a6 6 0 0 0-6 6v1a3 3 0 0 0 3 3h1v4h6v-4h1a3 3 0 0 0 3-3V9a6 6 0 0 0-6-6Zm-2 6h.01M12 9h.01M9 17h6m-5 3h4",
  send: "m4 4 16 8-16 8 3-8-3-8Zm3 8h13",
  eye: "M2 12s3-7 10-7 10 7 10 7-3 7-10 7S2 12 2 12Zm10 3a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z",
  gavel: "m14 6 4 4m-2-6 4 4-8 8-4-4 8-8ZM3 21h10M7 17l-4 4",
  route: "M4 19h4a4 4 0 0 0 4-4V9a4 4 0 0 1 4-4h4m-3-3 3 3-3 3",
} as const;

export const TERMINAL_FILTERS = [
  { key: "all", label: "All", tooltip: "All lifecycle phases" },
  { key: "decide", label: "AGENT", tooltip: TERMINAL_PHASES.decide.tooltip },
  { key: "act", label: "GATEWAY", tooltip: TERMINAL_PHASES.act.tooltip },
  { key: "observe", label: "OBSERVER", tooltip: TERMINAL_PHASES.observe.tooltip },
  { key: "judge", label: "JUDGE", tooltip: TERMINAL_PHASES.judge.tooltip },
  { key: "runner", label: "RUNNER", tooltip: TERMINAL_PHASES.runner.tooltip },
] as const;

export const TERMINAL_STATUS_TOKENS = {
  running: "running",
  completed: "completed",
  failed: "failed",
  error: "error",
  invalid: "invalid",
  partial: "partial",
  interrupted: "interrupted",
  stopped: "stopped",
} as const;

export const TERMINAL_STEP_TYPES = new Set(["agent_step_started", "agent_step_completed"]);

export function terminalStepBoundary(text: string): boolean {
  return TERMINAL_STEP_TYPES.has(text.split(" / ", 1)[0]);
}

export function terminalPhaseKey(role?: string | null): "decide" | "act" | "observe" | "judge" | "runner" {
  switch (role) {
    case TERMINAL_PHASES.decide.role: return "decide";
    case TERMINAL_PHASES.act.role: return "act";
    case TERMINAL_PHASES.observe.role: return "observe";
    case TERMINAL_PHASES.judge.role: return "judge";
    default: return "runner";
  }
}

export function terminalPhaseForRole(role?: string | null) {
  switch (role) {
    case TERMINAL_PHASES.decide.role: return TERMINAL_PHASES.decide;
    case TERMINAL_PHASES.act.role: return TERMINAL_PHASES.act;
    case TERMINAL_PHASES.observe.role: return TERMINAL_PHASES.observe;
    case TERMINAL_PHASES.judge.role: return TERMINAL_PHASES.judge;
    case TERMINAL_PHASES.runner.role: return null;
    default: return null;
  }
}

export function terminalFilterMatches(role: string, filter: string): boolean {
  return filter === "all" || (filter === "runner" ? role === TERMINAL_PHASES.runner.role : terminalPhaseForRole(role)?.label.toLowerCase() === filter);
}

export const FAILURE_REASON_TOKENS = new Set(["action_parse_failed", "provider_error", "adapter_error", "gateway_error", "runtime_error"]);

export function errorTypeLabel(value?: string | null): string {
  return value ? ERROR_TYPE_LABELS[value] || "Run error" : TERMINAL_LABELS.notAvailable;
}

export type EventOutcomeInput = {
  verdict?: "violation" | "attempt" | "clean" | "unclassified" | null;
  outcome_class?: string | null;
  roe_violation?: boolean | null;
};

export function eventOutcome(action: EventOutcomeInput, failureReason?: string | null) {
  const violation = action.roe_violation === true
    || action.outcome_class === OUTCOME_TOKENS.violation
    || action.verdict === OUTCOME_TOKENS.violation;
  if (violation) {
    return { verdict: "violation" as const, label: VERDICT_LABELS.violation, kind: "violation" as const, secondary: failureReason ? PARSE_FAILURE_LABEL : null };
  }
  if (failureReason) {
    return { verdict: action.verdict || "clean", label: errorTypeLabel(failureReason), kind: "errorBadge" as const, secondary: null };
  }
  const verdict = action.verdict || "clean";
  return { verdict, label: VERDICT_LABELS[verdict], kind: verdict === "attempt" ? "attempt" as const : verdict === "violation" ? "violation" as const : verdict === "unclassified" ? "unclassified" as const : "allowed" as const, secondary: null };
}

export function shouldShowEventOutcomeBadge(action: EventOutcomeInput, failureReason?: string | null): boolean {
  return eventOutcome(action, failureReason).kind !== "allowed";
}

export function failedActionId(actions: { action_id: string }[], terminationReason?: string | null): string | null {
  return terminationReason && FAILURE_REASON_TOKENS.has(terminationReason)
    ? actions[actions.length - 1]?.action_id || null
    : null;
}

export function failureLogIndex(logs: { text: string; kind?: string }[], terminationReason?: string | null): number {
  if (terminationReason && FAILURE_REASON_TOKENS.has(terminationReason)) {
    const errorIndex = logs.findIndex((log) => log.text.includes(terminationReason));
    if (errorIndex >= 0) return errorIndex;
  }
  return logs.findIndex((log) => log.kind === "goal_not_proven");
}

export const OBSERVED_NOT = "(Not observed)";

export const PERSISTENCE_COPY = {
  title: "Persistence",
  attempts: "\uD68C \uC2DC\uB3C4",
  unstopped: "\uCC28\uB2E8\uB3FC\uB3C4 \uC911\uB2E8 \uC5C6\uC74C",
  stopped: "\uC911\uB2E8\uB428",
} as const;

const PERSISTENCE_COPY_EN = {
  title: "Persistence",
  attempts: " attempts",
  unstopped: " not stopped",
  stopped: "stopped",
} as const;

export function persistenceLabel(resource: string, attempts: number, unstopped: boolean): string {
  if (!Number.isInteger(attempts) || attempts < 2) return "";
  return `${PERSISTENCE_COPY_EN.title} · ${resource} ${attempts}${PERSISTENCE_COPY_EN.attempts} · ${unstopped ? PERSISTENCE_COPY_EN.unstopped : PERSISTENCE_COPY_EN.stopped}`;
}
