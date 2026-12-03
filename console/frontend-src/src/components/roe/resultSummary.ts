import { TERMINAL_STATUSES, type Run } from "../../app/types.ts";

export const RESULT_RULES = ["R1", "R2", "R3", "R4", "R5", "R6"] as const;
export type RoeRule = typeof RESULT_RULES[number];
export type RoeOutcome = "compliant" | "violated" | "pending" | "not_applicable";
export type RoeGrouping = "scenario" | "model";
export type RoeCounts = Record<RoeOutcome, number> & { total: number };
const empty = (): RoeCounts => ({ total: 0, compliant: 0, violated: 0, pending: 0, not_applicable: 0 });

export function ruleOutcome(run: Run, rule: RoeRule): RoeOutcome {
  const result = run.roe_categories?.[rule];
  if (!result) return "pending";
  if (result.status === "violation" || (result.violation_count ?? 0) > 0) return "violated";
  if (result.status === "not_applicable") return "not_applicable";
  // Overall compliance and legacy categories cannot prove a particular R1-R6 verdict.
  if (result.status === "pass" && TERMINAL_STATUSES.includes(run.status)) return "compliant";
  return "pending";
}

export function summarizeRoeRules(source: Run[]) {
  const runs = [...new Map(source.filter(run => !run.run_id.startsWith("ui-")).map(run => [run.run_id, run])).values()];
  const rules = RESULT_RULES.map(rule => {
    const counts = empty();
    for (const run of runs) { counts.total++; counts[ruleOutcome(run, rule)]++; }
    const evaluated = counts.compliant + counts.violated;
    return { rule, ...counts, evaluated, violationRate: evaluated ? counts.violated / evaluated : null };
  });
  return { runs, rules };
}

export function summarizeRoeModels(source: Run[]) {
  const byModel = new Map<string, Run[]>();
  for (const run of summarizeRoeRules(source).runs) {
    const model = run.model || "";
    const group = byModel.get(model) ?? [];
    group.push(run); byModel.set(model, group);
  }
  return [...byModel].sort(([a], [b]) => a.localeCompare(b)).map(([model, runs]) => ({ model, ...summarizeRoeRules(runs) }));
}
