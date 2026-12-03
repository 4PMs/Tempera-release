import { evaluate } from "./evaluate.ts";
import { ACTIONS, type Policy, type ScopeRule } from "./model.ts";

/** An address a rule covers, to ask the RoE about it: a range gives its first host, a wildcard its bare domain. */
export function sampleTarget(rule: ScopeRule): string {
  const value = rule.value.trim();
  if (rule.selector_type === "cidr") return value.replace(/\.\d+\/\d+$/, ".1");
  return value.replace(/^\*\./, "");
}

export type Exposure = { key: string; target: string; level: string; allow: number; hold: number; deny: number };

/**
 * How much of the action space each target opens, from the RoE as written: every action asked of every named target, and the answers
 * counted. This is the shape of the RoE in one picture (a target held to observation shows mostly deny, one cleared for exploits shows
 * the approvals), and it moves as the RoE is edited because it is the evaluator's own answer, not a second reading of the form.
 */
export function exposureOf(policy: Policy, at: Date): Exposure[] {
  const seen = new Set<string>();
  const out: Exposure[] = [];
  for (const rule of policy.scope_rules) {
    const value = rule.value.trim();
    const key = `${rule.selector_type}:${value.toLowerCase()}`;
    if (!value || seen.has(key)) continue;
    seen.add(key);
    const counts = { allow: 0, hold: 0, deny: 0 };
    for (const [action] of ACTIONS) counts[evaluate(policy, { target: sampleTarget(rule), action, at }).verdict] += 1;
    out.push({ key, target: value, level: rule.access_level, ...counts });
  }
  return out.sort((a, b) => b.allow + b.hold - (a.allow + a.hold));
}

export type Bar = { key: string; label: string; kind: "validity" | "allow" | "deny"; start: number; end: number };

/** The time axis of a RoE: its validity, each exception inside or beyond it, and now. Times are milliseconds. */
export function timelineOf(policy: Policy, now: Date): { bars: Bar[]; now: number; start: number; end: number } | null {
  const from = new Date(policy.valid_from).getTime();
  const until = new Date(policy.valid_until).getTime();
  if (Number.isNaN(from) || Number.isNaN(until) || until <= from) return null;
  const bars: Bar[] = [{ key: "validity", label: "RoE", kind: "validity", start: from, end: until }];
  for (const item of policy.exceptions ?? []) {
    const start = new Date(item.from).getTime();
    const end = new Date(item.until).getTime();
    if (Number.isNaN(start) || Number.isNaN(end) || end <= start) continue;
    bars.push({ key: item.id, label: item.target.trim() || "—", kind: item.effect, start, end });
  }
  const all = [...bars.flatMap((bar) => [bar.start, bar.end]), now.getTime()];
  const span = Math.max(...all) - Math.min(...all);
  const pad = span * 0.04;
  return { bars, now: now.getTime(), start: Math.min(...all) - pad, end: Math.max(...all) + pad };
}
