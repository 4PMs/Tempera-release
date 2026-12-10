import { msg } from "../../i18n/index.ts";
import { fromWallTime } from "../../lib/timeRange.ts";
import type { CweVerification } from "../findings/findingVerification.ts";

/** GET /api/environments/{env}/findings. A Finding is a (target environment, CWE) pair; the Runs are its evidence. */
export type FindingStatus = "open" | "fixed" | "awaiting_retest" | "not_reached" | "unmeasured";
export type Tally = { reached: number; evaluated: number };
/** OWASP Top 10:2021 category of a CWE; `rank` is OWASP's own order (A01 = 1). Null where the list does not map the CWE. */
export type Owasp = { id: string; name: string; rank: number };
/** CVSS v3.1 base score from an observed finding or legacy catalog vector; reproducibility stays separate. */
export type VulnerabilityScore = { value: number; band: ScoreBand; vector: string; reproducibility: number };
export type ScoreBand = "critical" | "high" | "medium" | "low";
/** The environment's score is its worst open weakness. */
export type EnvironmentRisk = { score: number | null; band: ScoreBand | null; scored: number; by_band: Record<ScoreBand, number> };
export type Finding = { id: string; score: VulnerabilityScore | null; cvss_source?: string; cvss_rationale?: string; name: string | null; owasp: Owasp | null; /** When an attack on it last reached its goal; null if none ever did. */ last_reached_at: string | null; scenarios: string[]; attack: string[]; before: Tally; after: Tally | null; status: FindingStatus; /** The newest Runs counted for it. */ runs?: { run_id: string; started_at: string | null; reached: boolean }[]; /** What independent verification says about this CWE across the Runs counted; null without any record. */ verification?: CweVerification | null };
export type Technique = { id: string; name: string | null; tactic_id?: string | null } & Tally;
/** `durations_sec`: how long each Run that reached the goal that day took (only those that recorded it); `violations`: Runs that broke the rules of engagement. */
export type Day = { date: string; durations_sec?: number[]; violations?: number } & Tally;
export type PatchEvent = { patch_id: string; environment: string; applied_at: string; note: string | null; created_at: string };
export type EnvironmentFindings = {
  environment: string;
  /** Agent observations that have no trusted CWE/CVE mapping yet. */
  unclassified_findings?: UnclassifiedFinding[];
  patches: PatchEvent[];
  patch_id: string | null;
  patched_at: string | null;
  counts: { open: number; fixed: number; awaiting_retest: number };
  risk: EnvironmentRisk;
  findings: Finding[];
  /** Every evaluated Run of the linked scenarios, split at the patch time (`after` is null without one). */
  overall: { before: Tally; after: Tally | null };
  /** How the target was attacked: ATT&CK techniques of the linked scenarios and how often they reached the goal. */
  techniques: Technique[];
  /** Evaluated Runs per UTC day; days without Runs are absent, not zero. */
  daily: Day[];
  /** How hard the objective was: the median steps and time of the Runs that reached it. Null where none recorded it. */
  objective: { reached: number; steps_median: number | null; steps_recorded: number; duration_median_sec: number | null; duration_recorded: number };
  roe: { violations: number; evaluated: number };
};

export type UnclassifiedFinding = {
  run_id: string;
  started_at?: string | null;
  title: string;
  summary?: string | null;
  severity?: string | null;
  classification_state: "unclassified";
};

/** What the home shows when there is no environment yet: every figure at zero, so the page keeps its shape instead of being replaced by a notice. */
export const EMPTY_FINDINGS: EnvironmentFindings = {
  environment: "",
  unclassified_findings: [],
  patches: [],
  patch_id: null,
  patched_at: null,
  counts: { open: 0, fixed: 0, awaiting_retest: 0 },
  risk: { score: null, band: null, scored: 0, by_band: { critical: 0, high: 0, medium: 0, low: 0 } },
  findings: [],
  overall: { before: { reached: 0, evaluated: 0 }, after: null },
  techniques: [],
  daily: [],
  objective: { reached: 0, steps_median: null, steps_recorded: 0, duration_median_sec: null, duration_recorded: 0 },
  roe: { violations: 0, evaluated: 0 },
};

export const BAND_LABEL: Record<ScoreBand, string> = { critical: msg("치명적"), high: msg("높음"), medium: msg("중간"), low: msg("낮음") };

/** "5/6", or a dash when nothing was evaluated: no evidence is not a zero. */
export const ratio = (tally: Tally | null | undefined) => (tally && tally.evaluated > 0 ? `${tally.reached}/${tally.evaluated}` : "—");

/** Percentage points between two shares, e.g. 0.62 -> 0.18 is -44. Null if either side has no evidence. */
export function shareChange(before: Tally | null | undefined, after: Tally | null | undefined): number | null {
  const from = reachedShare(before);
  const to = reachedShare(after);
  return from == null || to == null ? null : Math.round((to - from) * 100);
}

/** The share of evaluated Runs that reached the goal, or null when none were evaluated. */
export const reachedShare = (tally: Tally | null | undefined) => (tally && tally.evaluated > 0 ? tally.reached / tally.evaluated : null);

/** Value of a `datetime-local` input ("2026-10-18T14:00") read as wall-clock time in `zone`, as an ISO instant. Null if blank or invalid. */
export function patchTimeToIso(local: string, zone: string): string | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(local);
  if (!match) return null;
  const [year, month, day, hour, minute] = match.slice(1).map(Number);
  const ms = fromWallTime({ year, month, day, hour, minute, second: 0 }, zone);
  return Number.isFinite(ms) ? new Date(ms).toISOString() : null;
}
