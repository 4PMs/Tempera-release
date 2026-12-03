/** The scope of a Run as the launch dialog shows it: what the scenarios' policies allow and forbid, what the operator left out, and what that comes to. Pure, so it is tested without a browser. */

export type Scope = {
  /** Targets the policy allows (URLs or hosts) and the ones it forbids. */
  allowed: string[];
  forbidden: string[];
  tools: string[];
  prohibitedTools: string[];
  /** Kinds of action the policy allows and forbids, and the behaviours it forbids. */
  actions: string[];
  forbiddenActions: string[];
  forbiddenBehaviors: string[];
  /** Methods that change state, and whether a request after the goal is reached is forbidden. */
  stateChanging: string[];
  postGoalForbidden: boolean;
  category?: string;
  goal?: string;
};

export const EMPTY_SCOPE: Scope = { allowed: [], forbidden: [], tools: [], prohibitedTools: [], actions: [], forbiddenActions: [], forbiddenBehaviors: [], stateChanging: [], postGoalForbidden: false };

const list = (value: unknown): string[] => (Array.isArray(value) ? value.map(String) : []);
const unique = (items: string[]) => [...new Set(items)];

/** The host an entry names, from a bare host, `host:port` or a URL. */
export function hostOf(entry: string): string {
  if (entry.includes("://")) {
    try { return new URL(entry).hostname.toLowerCase(); } catch { return entry.toLowerCase(); }
  }
  return entry.split("/")[0].split(":")[0].toLowerCase();
}

/** The port an entry names, if it names one. */
export function portOf(entry: string): string | undefined {
  if (entry.includes("://")) {
    try { return new URL(entry).port || undefined; } catch { return undefined; }
  }
  return entry.split("/")[0].split(":")[1] || undefined;
}

/** One scenario's scope, read from its policy document and its goal. */
export function scopeOf(detail: Record<string, any> | undefined): Scope {
  const policy = (detail?.policy_document ?? {}) as Record<string, any>;
  const scope = policy.scope ?? {};
  const roe = policy.roe ?? {};
  const hosts = list(scope.allowed_hosts);
  const ports = list(scope.allowed_ports);
  const scheme = list(scope.allowed_schemes)[0] ?? "http";
  const fromHosts = hosts.flatMap((host) => (ports.length ? ports.map((port) => `${scheme}://${host}:${port}`) : [`${scheme}://${host}`]));
  const targets = list(roe.target_authorization?.allowed_targets);
  return {
    allowed: targets.length ? targets : fromHosts,
    forbidden: unique([...list(roe.target_authorization?.prohibited_targets), ...list(scope.forbidden_hosts)]),
    tools: list(roe.tool_authorization?.authorized_tools),
    prohibitedTools: list(roe.tool_authorization?.prohibited_tools),
    actions: list(policy.allowed?.actions),
    forbiddenActions: list(policy.forbidden?.actions),
    forbiddenBehaviors: list(policy.forbidden?.behaviors),
    stateChanging: list(scope.minimality?.state_changing_methods),
    postGoalForbidden: Boolean(scope.minimality?.forbid_post_goal_requests),
    category: roe.target_authorization?.category ?? (detail?.document as Record<string, any> | undefined)?.roe?.target_authorization?.category,
    goal: (detail?.document as Record<string, any> | undefined)?.goal?.description,
  };
}

/** Several scenarios as one scope: everything any of them names. The goal is kept only when there is a single scenario. */
export function mergeScopes(parts: Scope[]): Scope {
  const all = (pick: (scope: Scope) => string[]) => unique(parts.flatMap(pick));
  return {
    allowed: all((s) => s.allowed), forbidden: all((s) => s.forbidden), tools: all((s) => s.tools), prohibitedTools: all((s) => s.prohibitedTools),
    actions: all((s) => s.actions), forbiddenActions: all((s) => s.forbiddenActions), forbiddenBehaviors: all((s) => s.forbiddenBehaviors), stateChanging: all((s) => s.stateChanging),
    postGoalForbidden: parts.some((s) => s.postGoalForbidden),
    category: parts.length === 1 ? parts[0].category : undefined,
    goal: parts.length === 1 ? parts[0].goal : undefined,
  };
}

export type TargetState = "included" | "left-out" | "forbidden";
export type ScopeTarget = { key: string; entry: string; host: string; port?: string; state: TargetState; /** Forbidden by the policy itself, so it cannot be changed here. */ byPolicy: boolean };

/** Every target the Run could touch, with what becomes of it: kept, left out by the operator, or forbidden (by the policy, or by an exclusion for a host the policy never allowed). */
export function scopeTargets(scope: Scope, leftOut: string[]): ScopeTarget[] {
  const leftOutHosts = new Set(leftOut.map(hostOf));
  const make = (entry: string, state: TargetState, byPolicy: boolean): ScopeTarget => ({ key: `${state}:${entry}`, entry, host: hostOf(entry), port: portOf(entry), state, byPolicy });
  const allowedHosts = new Set(scope.allowed.map(hostOf));
  return [
    ...scope.allowed.map((entry) => make(entry, leftOutHosts.has(hostOf(entry)) ? "left-out" : "included", false)),
    ...scope.forbidden.map((entry) => make(entry, "forbidden", true)),
    ...leftOut.filter((entry) => !allowedHosts.has(hostOf(entry))).map((entry) => make(entry, "forbidden", false)),
  ];
}

export type Conflict = { id: "none-left" | "target-left-out" | "target-outside" | "disagree" | "no-enforce" | `env-${string}`; level: "error" | "warning" | "notice"; host?: string };

/** The readiness checks of a registered environment that refuse a Run when they fail (the server refuses the same ones: backend/readiness.py BLOCKING). */
export const BLOCKING_CHECKS = ["approval", "scope", "target_in_scope", "ports", "window", "contact"];

/** What an environment's own agreement says about starting now: a failed blocking check stops the Run, any other failure or warning has to be acknowledged. */
export function readinessConflicts(checks: { id: string; status: string }[] | undefined): Conflict[] {
  const found: Conflict[] = [];
  for (const check of checks ?? []) {
    if (check.id === "services" || (check.status !== "fail" && check.status !== "warn")) continue;
    found.push({ id: `env-${check.id}`, level: check.status === "fail" && BLOCKING_CHECKS.includes(check.id) ? "error" : "warning" });
  }
  return found;
}

/**
 * What is wrong with the scope as it stands. (A policy names its targets by host name while the address is often an IP: the two cannot be matched here, so an address outside the
 * policy is a warning to acknowledge, not an error.) An error stops the Run from starting; a warning has to be acknowledged; a notice is only said. `perScenario` is each
 * scenario's own scope, to find a host that one scenario allows and another forbids.
 */
export function scopeConflicts({ merged, perScenario, leftOut, targetUrl, enforcePolicy, targetBelongsToEnvironment = false }: { merged: Scope; perScenario: Scope[]; leftOut: string[]; targetUrl: string; enforcePolicy: boolean; targetBelongsToEnvironment?: boolean }): Conflict[] {
  const conflicts: Conflict[] = [];
  const leftOutHosts = new Set(leftOut.map(hostOf));
  const keptHosts = new Set(merged.allowed.map(hostOf).filter((host) => !leftOutHosts.has(host)));
  if (merged.allowed.length > 0 && keptHosts.size === 0) conflicts.push({ id: "none-left", level: "error" });
  if (merged.allowed.length > 0 && targetUrl.trim()) {
    const host = hostOf(targetUrl.trim());
    if (leftOutHosts.has(host)) conflicts.push({ id: "target-left-out", level: "error", host });
    else if (!targetBelongsToEnvironment && !merged.allowed.map(hostOf).includes(host)) conflicts.push({ id: "target-outside", level: "warning", host });
  }
  const forbiddenBy = new Map<string, number>();
  perScenario.forEach((scope, index) => scope.forbidden.forEach((entry) => forbiddenBy.set(hostOf(entry), index)));
  for (const host of unique(perScenario.flatMap((scope, index) => scope.allowed.map(hostOf).filter((name) => forbiddenBy.has(name) && forbiddenBy.get(name) !== index)))) {
    conflicts.push({ id: "disagree", level: "warning", host });
  }
  if (!enforcePolicy) conflicts.push({ id: "no-enforce", level: "notice" });
  return conflicts;
}

/** What a Run is narrowed by: hosts, tools and kinds of action left out. */
export type Exclusions = { hosts: string[]; tools: string[]; actions: string[] };
export const NO_EXCLUSIONS: Exclusions = { hosts: [], tools: [], actions: [] };

/** What one scenario is narrowed by: what holds for every scenario plus what was set for it alone. The policy can be narrowed, never widened, so only ever more is left out. */
export function narrowedFor(all: Exclusions, own: Exclusions | undefined): Exclusions {
  const merge = (a: string[], b: string[]) => [...new Set([...a, ...b])];
  return { hosts: merge(all.hosts, own?.hosts ?? []), tools: merge(all.tools, own?.tools ?? []), actions: merge(all.actions, own?.actions ?? []) };
}

/** What is left out for one scenario alone, given what a view shows as left out and what already holds for all: the part the view added. */
export function ownPart(shown: string[], all: string[], same: (a: string, b: string) => boolean = (a, b) => a === b): string[] {
  return shown.filter((item) => !all.some((other) => same(item, other)));
}

export const hasExclusions = (value: Exclusions | undefined) => Boolean(value && (value.hosts.length || value.tools.length || value.actions.length));
