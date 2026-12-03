import type { PageRun } from "../run-history/types";

/** A managed target ID is the execution location; the scenario names the environment shown to users. */
export function logicalEnvironmentOf(
  run: Pick<PageRun, "environment" | "scenario">,
  scenarioEnvironments: ReadonlyMap<string, string>,
  logicalNames: ReadonlySet<string>,
): string | null {
  const recorded = run.environment;
  if (recorded && logicalNames.has(recorded)) return recorded;
  return scenarioEnvironments.get(run.scenario ?? "") ?? recorded ?? null;
}
