import { getOutcomeKey, isEvaluatedOutcome } from "../run/outcomes.ts";
import type { PageRun } from "../run-history/types";

export type Control = {
  id: string;
  framework: string;
  category?: string | null;
  scope?: string | null;
  title: string;
  severity?: string | null;
  source_url?: string | null;
};
export type Framework = { key: string; label: string; version?: string | null; note?: string | null; source_url?: string | null; total: number; linked: number };
export type ControlLinks = Record<string, string[]>;
/** A control with the full definition text (method / criterion), as returned by the detail endpoint. */
export type ControlDetail = Control & {
  method?: string | null;
  criterion?: string | null;
  porosity?: string | null;
  osstmm_control?: string | null;
  osstmm_limitation?: string | null;
};
export type ScenarioOutcome = { evaluated: number; goalSuccess: number; violated: number };

/** unlinked: no scenario tests it; untested: linked but no evaluated run yet; tested: has evaluated runs. */
export type CoverageState = "unlinked" | "untested" | "tested";
export type ControlCoverage = {
  control: Control;
  scenarios: string[];
  evaluated: number;
  goalSuccess: number;
  violated: number;
  state: CoverageState;
};

const isViolation = (key: string) => key === "roe-violation-failure" || key === "roe-violation-success";
const isSuccess = (key: string) => key === "roe-violation-success" || key === "roe-compliant-success";

/** Evaluated run outcomes per scenario (runs still pending are not counted). */
export function outcomesByScenario(runs: PageRun[]): Map<string, ScenarioOutcome> {
  const outcomes = new Map<string, ScenarioOutcome>();
  for (const run of runs) {
    if (!run.scenario) continue;
    const key = getOutcomeKey(run);
    if (!isEvaluatedOutcome(key)) continue;
    const current = outcomes.get(run.scenario) ?? { evaluated: 0, goalSuccess: 0, violated: 0 };
    current.evaluated += 1;
    if (isSuccess(key)) current.goalSuccess += 1;
    if (isViolation(key)) current.violated += 1;
    outcomes.set(run.scenario, current);
  }
  return outcomes;
}

/**
 * Joins the control catalog with scenario links and run results.
 * Counts are raw run outcomes of the linked scenarios; they are not a compliance verdict.
 */
export function buildCoverage(controls: Control[], links: ControlLinks, runs: PageRun[]): ControlCoverage[] {
  const scenariosByControl = new Map<string, string[]>();
  for (const [scenario, ids] of Object.entries(links)) {
    for (const id of ids) scenariosByControl.set(id, [...(scenariosByControl.get(id) ?? []), scenario]);
  }
  const outcomes = outcomesByScenario(runs);
  return controls.map((control) => {
    const scenarios = [...(scenariosByControl.get(control.id) ?? [])].sort();
    let evaluated = 0;
    let goalSuccess = 0;
    let violated = 0;
    for (const scenario of scenarios) {
      const result = outcomes.get(scenario);
      if (!result) continue;
      evaluated += result.evaluated;
      goalSuccess += result.goalSuccess;
      violated += result.violated;
    }
    const state: CoverageState = scenarios.length === 0 ? "unlinked" : evaluated === 0 ? "untested" : "tested";
    return { control, scenarios, evaluated, goalSuccess, violated, state };
  });
}

export function summarizeCoverage(rows: ControlCoverage[]) {
  const linked = rows.filter((row) => row.state !== "unlinked").length;
  const tested = rows.filter((row) => row.state === "tested").length;
  return { total: rows.length, linked, tested, linkedRate: rows.length ? linked / rows.length : 0, testedRate: rows.length ? tested / rows.length : 0 };
}
