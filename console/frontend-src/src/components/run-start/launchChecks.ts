/**
 * What stands between the form as it is and a Run that may start, as a list the launch page shows instead of a button that is merely grey.
 * Two levels, as in the scope step: 시작 불가 (the Run cannot start until it is fixed) and 확인 필요 (it can, once the reader has said they have
 * seen it). The scope's own findings come in as they are; this only adds what the form itself lacks.
 */
import type { AdhocProblem } from "./adhocModel.ts";
import type { Conflict } from "./scopeModel.ts";

export type CheckLevel = "blocked" | "confirm";
/** Which part of the page deals with it: the list links there. */
export type CheckSection = "address" | "target" | "agent" | "scope" | "authorize";
export type LaunchCheck = { id: string; level: CheckLevel; section: CheckSection; conflict?: Conflict; adhoc?: AdhocProblem };

export function launchChecks(input: { scenarioCount: number; modelNames: string[]; conflicts: Conflict[]; acknowledged: boolean; authorized: boolean; adhocProblems?: AdhocProblem[]; addressMissing?: boolean }): LaunchCheck[] {
  const checks: LaunchCheck[] = [];
  if (input.addressMissing) checks.push({ id: "no-address", level: "blocked", section: "address" });
  for (const problem of input.adhocProblems ?? []) checks.push({ id: `adhoc-${problem.id}`, level: "blocked", section: "target", adhoc: problem });
  if (input.scenarioCount === 0) checks.push({ id: "no-scenario", level: "blocked", section: "target" });
  if (input.modelNames.length === 0 || input.modelNames.some((name) => !name.trim())) checks.push({ id: "no-model", level: "blocked", section: "agent" });
  for (const conflict of input.conflicts) {
    if (conflict.level === "error") checks.push({ id: `scope-${conflict.id}${conflict.host ? `:${conflict.host}` : ""}`, level: "blocked", section: "scope", conflict });
  }
  const needsAck = input.conflicts.some((conflict) => conflict.level === "warning");
  if (needsAck && !input.acknowledged) checks.push({ id: "scope-acknowledge", level: "confirm", section: "scope" });
  if (!input.authorized) checks.push({ id: "authorize", level: "confirm", section: "authorize" });
  return checks;
}

export const isBlocked = (checks: LaunchCheck[]) => checks.some((check) => check.level === "blocked");
/** The checks the list shows: the authorization is a box right above the button, so it is not repeated as a line. */
export const listed = (checks: LaunchCheck[]) => checks.filter((check) => check.id !== "authorize");
