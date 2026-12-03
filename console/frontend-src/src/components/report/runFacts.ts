import { SEVERITIES, type Derived, type ReportDoc, type Severity } from "./types";

export type Verdict = "goal" | "violation" | "blocked" | "allowed";
/** The verdict of a step as the console decides it. */
export const verdictOf = (action: { roe_status: string | null; decision: string | null }): Verdict => (action.roe_status === "goal" ? "goal" : action.roe_status === "escaped" ? "violation" : action.decision === "blocked" ? "blocked" : "allowed");

/** What the document says in its first table, taken from the Run: the writer of the summary should not have to repeat it. */
export function runFacts(derived: Derived, doc: ReportDoc): { goal: boolean | null; seconds: number | null; worst: Severity | undefined; findings: number; blocked: number; broken: number } {
  const kinds = derived.actions.map(verdictOf);
  return {
    goal: derived.run.goal_success ?? null,
    seconds: doc.scope.duration_sec ?? derived.run.duration_sec ?? null,
    worst: SEVERITIES.find((severity) => derived.severity_counts[severity] > 0),
    findings: doc.findings.length,
    blocked: kinds.filter((kind) => kind === "blocked").length,
    broken: kinds.filter((kind) => kind === "violation").length,
  };
}
