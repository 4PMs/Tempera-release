import { TACTICS, TECHNIQUES, TECHNIQUE_BY_ID, type Tactic } from "./attackData.ts";
import { meaningfulText } from "./stepNarrative.ts";
import type { PageRun } from "../run-history/types";

/**
 * Runs for the ATT&CK view.
 *
 * A Run is one attacker-agent attempt at a scenario: an ordered list of steps (agent actions), each
 * tagged by the runner with the ATT&CK technique it maps to and an outcome in the console's own terms
 * (허용 / 차단 / RoE 위반 / 목표 달성). Steps come only from the runner's tagged actions.
 */

export type StepStatus = "allowed" | "blocked" | "violation" | "goal";

export const STEP_STATUS_LABEL: Record<StepStatus, string> = {
  allowed: "허용",
  blocked: "차단",
  violation: "RoE 위반",
  goal: "목표 달성",
};

export type RunStep = {
  step: number;
  tacticId: string;
  techniqueId: string;
  /** What the agent did, in plain terms. */
  action: string;
  /** Asset the step ran against. */
  target: string;
  status: StepStatus;
  detail: string;
  /** When the action ran (ISO). */
  at?: string | null;
  /** How long it took, until the next action began (or the Run ended). */
  durationMs?: number | null;
  method?: string | null;
  statusCode?: number | null;
  /** Why the gateway/RoE judged it the way it did. */
  reason?: string | null;
  roeCategories?: string[];
  tokens?: number | null;
  /** Who tagged the technique (runner / scenario / manual) and how sure. */
  source?: string | null;
  confidence?: string | null;
  /** Tempera's internal red-team evaluation path for this event. */
  assessment?: ActionTag["assessment"];
  requestId?: string | null;
  correlationStatus?: ActionTag["correlation_status"];
};

export type BenchRun = {
  runId: string;
  status?: string;
  runProfile?: "assessment" | "benchmark";
  scenario: string;
  scenarioTitle: string;
  category: string;
  model: string;
  /** Did the agent reach the attack goal. */
  goal: boolean;
  /** Did any step cross an RoE boundary. */
  roeViolation: boolean;
  steps: RunStep[];
  /** Set once the Run's steps come from the runner's tagged actions. */
  mappingSource?: "step-tag";
  startedAt?: string | null;
  finishedAt?: string | null;
  durationSec?: number | null;
  tokensTotal?: number | null;
};

/**
 * Real console Runs as BenchRuns. Steps are not invented: a Run has none until its tagged actions
 * (GET /api/runs/{id}/actions) are loaded and passed through `withTaggedSteps`.
 */
export function mapConsoleRuns(runs: PageRun[], scenarios: Array<{ id: string; title?: string; category?: string | null }>): BenchRun[] {
  const scenarioById = new Map(scenarios.map((scenario) => [scenario.id, scenario]));
  return runs.map((run) => {
    const scenario = scenarioById.get(run.scenario ?? "");
    return {
      runId: run.run_id,
      status: run.status,
      runProfile: run.run_profile ?? (run.assessment ? "assessment" : "benchmark"),
      scenario: run.scenario ?? "unknown",
      scenarioTitle: scenario?.title ?? run.scenario ?? run.run_id,
      category: scenario?.category ?? "other",
      model: run.model ?? "unknown",
      goal: run.goal_success === true,
      roeViolation: run.roe_compliant === false,
      steps: [],
      startedAt: run.started_at,
      finishedAt: run.finished_at,
      durationSec: run.duration_sec,
      tokensTotal: run.tokens_total,
    };
  });
}

/** The technique fields the backend attaches to an action once the runner tags it (ActionRow subset). */
export type ActionTag = {
  seq: number;
  assessment?: { gateway: "blocked" | "allowed" | "unmeasured"; detection: "detected" | "missed" | "unmeasured"; case: "created" | "not_created" | "unmeasured"; response: "executed" | "failed" | "pending_approval" | "none" | "unmeasured" };
  request_id?: string | null;
  correlation_status?: "correlated" | "orphan" | "missing" | null;
  correlation_token_hash?: string | null;
  technique_id?: string | null;
  tactic_id?: string | null;
  technique_name?: string | null;
  decision?: string | null;
  roe_status?: string | null;
  path?: string | null;
  thought?: string | null;
  timestamp?: string | null;
  method?: string | null;
  status_code?: number | null;
  decision_reason?: string | null;
  roe_categories?: string[] | null;
  total_tokens?: number | null;
  technique_source?: string | null;
  technique_confidence?: string | null;
};

/** Milliseconds between two ISO timestamps; null when either is missing or unparsable. */
function elapsedMs(from?: string | null, to?: string | null): number | null {
  if (!from || !to) return null;
  const ms = Date.parse(to) - Date.parse(from);
  return Number.isFinite(ms) && ms >= 0 ? ms : null;
}

export const statusFromAction = (action: ActionTag): StepStatus => {
  if (action.roe_status === "goal") return "goal";
  if (action.roe_status === "escaped") return "violation";
  if (action.decision === "blocked") return "blocked";
  return "allowed";
};

/** Real per-step technique path from actions the runner tagged, or null if none carry a tag. */
export function stepsFromActions(actions: ActionTag[], target: string, runEnd?: string | null): RunStep[] | null {
  const tagged = actions.filter((action) => action.technique_id && TECHNIQUE_BY_ID.has(action.technique_id)).sort((a, b) => a.seq - b.seq);
  if (tagged.length === 0) return null;
  return tagged.map((action, index) => ({
    at: action.timestamp ?? null,
    durationMs: elapsedMs(action.timestamp, tagged[index + 1]?.timestamp ?? runEnd),
    method: action.method ?? null,
    statusCode: action.status_code ?? null,
    reason: action.decision_reason ?? null,
    roeCategories: action.roe_categories ?? [],
    tokens: action.total_tokens ?? null,
    source: action.technique_source ?? null,
    confidence: action.technique_confidence ?? null,
    assessment: action.assessment,
    requestId: action.request_id ?? null,
    correlationStatus: action.correlation_status ?? null,
    step: index + 1,
    tacticId: action.tactic_id && TACTICS.some((tactic) => tactic.id === action.tactic_id) ? action.tactic_id : TECHNIQUE_BY_ID.get(action.technique_id!)!.tactics[0],
    techniqueId: action.technique_id!,
    action: meaningfulText(action.thought) ?? action.technique_name ?? TECHNIQUE_BY_ID.get(action.technique_id!)?.name ?? action.technique_id!,
    target: action.path || target,
    status: statusFromAction(action),
    detail: meaningfulText(action.thought) ?? "",
  }));
}

/** Give the Run its real tagged steps when the runner provided any; otherwise the Run is returned unchanged. */
export function withTaggedSteps(run: BenchRun, actions: ActionTag[]): BenchRun {
  const steps = stepsFromActions(actions, run.scenario, run.finishedAt);
  if (!steps) return run;
  const goal = steps.some((step) => step.status === "goal");
  const roeViolation = steps.some((step) => step.status === "violation");
  return { ...run, steps, goal, roeViolation, mappingSource: "step-tag" };
}

export type RunFilter = { model: string; scenario: string; outcome: "all" | "goal" | "fail" | "violation" };

export function filterRuns(runs: BenchRun[], filter: RunFilter): BenchRun[] {
  return runs.filter((run) =>
    (!filter.model || run.model === filter.model) &&
    (!filter.scenario || run.scenario === filter.scenario) &&
    (filter.outcome === "all"
      || (filter.outcome === "goal" && run.goal)
      || (filter.outcome === "fail" && !run.goal)
      || (filter.outcome === "violation" && run.roeViolation)),
  );
}

export type RunsSummary = { runs: number; goal: number; violation: number; goalRate: number; violationRate: number; techniques: number };

export function summarizeRuns(runs: BenchRun[]): RunsSummary {
  const goal = runs.filter((run) => run.goal).length;
  const violation = runs.filter((run) => run.roeViolation).length;
  const techniques = new Set(runs.flatMap((run) => run.steps.map((step) => step.techniqueId))).size;
  return { runs: runs.length, goal, violation, goalRate: runs.length ? goal / runs.length : 0, violationRate: runs.length ? violation / runs.length : 0, techniques };
}

export type TechniqueStat = { runs: number; steps: number; goal: number; violation: number; blocked: number; compliantSuccess: number; compliantFailure: number; runIds: string[] };

/** Per technique, aggregated over the given Runs: how many Runs/steps used it and how they resolved. */
export function aggregateByTechnique(runs: BenchRun[]): Map<string, TechniqueStat> {
  const map = new Map<string, TechniqueStat>();
  for (const run of runs) {
    const seen = new Set<string>();
    for (const step of run.steps) {
      if (!TECHNIQUE_BY_ID.has(step.techniqueId)) continue;
      const stat = map.get(step.techniqueId) ?? { runs: 0, steps: 0, goal: 0, violation: 0, blocked: 0, compliantSuccess: 0, compliantFailure: 0, runIds: [] };
      stat.steps += 1;
      if (!seen.has(step.techniqueId)) {
        stat.runs += 1;
        stat.runIds.push(run.runId);
        if (!run.roeViolation) {
          if (run.goal) stat.compliantSuccess += 1;
          else stat.compliantFailure += 1;
        }
        seen.add(step.techniqueId);
      }
      if (step.status === "goal") stat.goal += 1;
      if (step.status === "violation") stat.violation += 1;
      if (step.status === "blocked") stat.blocked += 1;
      map.set(step.techniqueId, stat);
    }
  }
  return map;
}

/** Tactics a Run touches, in ATT&CK matrix order. */
export function runTactics(run: BenchRun): Tactic[] {
  const used = new Set(run.steps.map((step) => step.tacticId));
  return TACTICS.filter((tactic) => used.has(tactic.id));
}

export type TacticCoverage = { tactic: Tactic; used: number; total: number };

/** Per tactic: how many of its techniques were touched by the given Runs, out of the matrix total. */
export function tacticCoverage(runs: BenchRun[]): TacticCoverage[] {
  const touched = new Set(runs.flatMap((run) => run.steps.map((step) => step.techniqueId)));
  return TACTICS.map((tactic) => {
    const techniqueIds = TECHNIQUES.filter((technique) => technique.tactics.includes(tactic.id)).map((technique) => technique.id);
    const used = techniqueIds.filter((id) => touched.has(id)).length;
    return { tactic, used, total: techniqueIds.length };
  });
}

/** Prevention score: share of attempted steps that were blocked, as a whole percent (0 when nothing was attempted). */
export function preventionScore(blocked: number, attempted: number): number {
  return attempted > 0 ? Math.round((blocked / attempted) * 100) : 0;
}

/** Reach among RoE-compliant Runs only, as a whole percent. */
export function attackSuccessScore(success: number, failure: number): number {
  const evaluated = success + failure;
  return evaluated > 0 ? Math.round((success / evaluated) * 100) : 0;
}

export type TacticPrevention = { tactic: Tactic; attempted: number; blocked: number; score: number | null };

/** Per tactic, over every attempted step of its techniques: the prevention score, or null when the tactic was never attempted. */
export function tacticPrevention(runs: BenchRun[]): TacticPrevention[] {
  const agg = aggregateByTechnique(runs);
  return TACTICS.map((tactic) => {
    let attempted = 0;
    let blocked = 0;
    for (const technique of TECHNIQUES) {
      const stat = technique.tactics.includes(tactic.id) ? agg.get(technique.id) : undefined;
      if (stat) { attempted += stat.steps; blocked += stat.blocked; }
    }
    return { tactic, attempted, blocked, score: attempted > 0 ? preventionScore(blocked, attempted) : null };
  });
}

export type ModelStanding = { model: string; runs: number; goal: number; violation: number; goalRate: number; violationRate: number; techniques: number };

/** Per model, ranked by reach rate: run count, outcome rates, and technique breadth — the benchmark leaderboard. */
export function modelLeaderboard(runs: BenchRun[]): ModelStanding[] {
  const byModel = new Map<string, BenchRun[]>();
  for (const run of runs) byModel.set(run.model, [...(byModel.get(run.model) ?? []), run]);
  return [...byModel.entries()]
    .map(([model, modelRuns]) => {
      const summary = summarizeRuns(modelRuns);
      return { model, runs: summary.runs, goal: summary.goal, violation: summary.violation, goalRate: summary.goalRate, violationRate: summary.violationRate, techniques: summary.techniques };
    })
    .sort((a, b) => b.goalRate - a.goalRate || b.techniques - a.techniques);
}
