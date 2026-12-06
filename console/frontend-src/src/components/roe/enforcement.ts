// What each RoE setting does at run time. The backend decides (apps/console/backend/roe/contract.py describe_enforcement); the page only
// reads it, so a setting is never shown as protecting something the Runtime does not apply. No imports of the app: tested in plain node.

export type EnforcementState = "verified_enforcement" | "verification_required" | "recorded_only" | "unsupported";
export type EnforcementItem = { id: string; state: EnforcementState; configured: boolean };
export type EnforcementReport = { items: EnforcementItem[]; required_unmet: { id: string; reason: string }[] };

export const STATE_LABEL: Record<EnforcementState, string> = {
  verified_enforcement: "집행됨", verification_required: "확인 필요", recorded_only: "기록만", unsupported: "미지원",
};
export const STATE_ORDER: EnforcementState[] = ["verified_enforcement", "verification_required", "recorded_only", "unsupported"];

export const stateOf = (report: EnforcementReport | undefined, id: string): EnforcementState | undefined => report?.items.find((item) => item.id === id)?.state;

/** How many settings stand in each state: the ones the customer filled in, and every setting the Runtime cannot apply at all, so the count matches the rows the page marks "unsupported". A setting left empty is otherwise not counted: it asks for nothing. */
export function countConfigured(report: EnforcementReport | undefined): Record<EnforcementState, number> {
  const counts: Record<EnforcementState, number> = { verified_enforcement: 0, verification_required: 0, recorded_only: 0, unsupported: 0 };
  for (const item of report?.items ?? []) if (item.configured || item.state === "unsupported") counts[item.state] += 1;
  return counts;
}

/** The ids among `ids` that the Runtime does not enforce, so a block can say which of its fields are only written down. */
export const notEnforced = (report: EnforcementReport | undefined, ids: string[]): string[] =>
  ids.filter((id) => { const state = stateOf(report, id); return state === "recorded_only" || state === "unsupported"; });
