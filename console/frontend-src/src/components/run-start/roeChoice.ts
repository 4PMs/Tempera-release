/** The RoE a Run starts under, and which of the testing areas it approves this Run keeps. The RoE is the ceiling: a Run picks some of its areas and never adds one. */

export const AREA_LABEL: Record<string, string> = {
  authentication: "인증", authorization: "접근 제어", input_validation: "입력값 검증", business_logic: "비즈니스 로직",
};
/** The goal the server recognises as an approved area, so it can fill that area's Coverage. */
const AREA_GOAL: Record<string, string> = {
  authentication: "Assess Authentication", authorization: "Assess Authorization",
  input_validation: "Assess Input Validation", business_logic: "Assess Business Logic",
};

export type RoeRow = {
  id: number; label?: string; version?: number; status?: string; active?: boolean; environment_id?: string;
  rules?: { objective_scope?: { areas?: string[] }; compiled_policy?: { objective_scope?: { areas?: string[] } } };
};

/** Approved, active RoEs a Run can be started under: the ones written for the Run's environment, or for none in particular. */
export const usableRoes = (rows: RoeRow[], environment: string): RoeRow[] =>
  rows.filter((row) => row.status === "approved" && row.active !== false && (!row.environment_id || !environment || row.environment_id === environment));

/** The testing areas a RoE approves. */
export const approvedAreas = (row: RoeRow | undefined): string[] =>
  (row?.rules?.objective_scope?.areas ?? row?.rules?.compiled_policy?.objective_scope?.areas ?? []).filter((id) => id in AREA_LABEL);

/** The areas this Run keeps: all of them until the operator unchecks one, and never none. */
export const keptAreas = (approved: string[], picked: string[] | null): string[] => {
  const kept = picked ? approved.filter((id) => picked.includes(id)) : approved;
  return kept.length ? kept : approved;
};

/** The objectives a request carries. Keeping every approved area sends nothing: the server then gives the Run all of them. */
export const roeObjectives = (approved: string[], picked: string[] | null): { goal: string }[] => {
  const kept = keptAreas(approved, picked);
  return kept.length === approved.length ? [] : kept.map((id) => ({ goal: AREA_GOAL[id] }));
};
