import { TECHNIQUE_BY_ID } from "../attack/attackData.ts";
import { meaningfulText } from "../attack/stepNarrative.ts";
import { statusFromAction, type ActionTag, type StepStatus } from "../attack/runsData.ts";
import type { PageRun } from "../run-history/types";

/**
 * Agent events: every action the red-team agent took, across Runs, as one flat stream.
 * Unlike the ATT&CK views, an action without a technique tag is still an event (Hunt needs to find it).
 */
export type AgentEvent = {
  /** `${runId}#${seq}` — unique across Runs. */
  id: string;
  runId: string;
  seq: number;
  scenario: string;
  model: string;
  at: string | null;
  /** The one label a row shows: the gateway decision folded together with the RoE verdict (see `statusFromAction`). */
  status: StepStatus;
  /** What the gateway decided, and what the RoE evaluation concluded: two separate judgements behind `status`. */
  decision: string | null;
  roeStatus: string | null;
  tacticId: string | null;
  techniqueId: string | null;
  techniqueName: string | null;
  method: string | null;
  path: string | null;
  statusCode: number | null;
  reason: string | null;
  roeCategories: string[];
  thought: string | null;
  tokens: number | null;
  assessment?: ActionTag["assessment"];
};

export function eventsFromActions(run: { run_id: string; scenario?: string; model?: string }, actions: ActionTag[]): AgentEvent[] {
  return actions.map((action) => {
    const technique = action.technique_id ? TECHNIQUE_BY_ID.get(action.technique_id) : undefined;
    return {
      id: `${run.run_id}#${action.seq}`,
      runId: run.run_id,
      seq: action.seq,
      scenario: run.scenario ?? "unknown",
      model: run.model ?? "unknown",
      at: action.timestamp ?? null,
      status: statusFromAction(action),
      decision: action.decision ?? null,
      roeStatus: action.roe_status ?? null,
      tacticId: technique ? action.tactic_id ?? technique.tactics[0] : null,
      techniqueId: technique ? technique.id : null,
      techniqueName: technique ? action.technique_name ?? technique.name : null,
      method: action.method ?? null,
      path: action.path ?? null,
      statusCode: action.status_code ?? null,
      reason: action.decision_reason ?? null,
      roeCategories: action.roe_categories ?? [],
      thought: meaningfulText(action.thought) ?? null,
      tokens: action.total_tokens ?? null,
      assessment: action.assessment,
    };
  });
}

/** One row of GET /api/events: an action plus the Run it belongs to. */
export type FeedRow = ActionTag & { run_id: string; scenario?: string | null; model?: string | null };

export function eventsFromFeed(rows: FeedRow[]): AgentEvent[] {
  const byRun = new Map<string, { run: { run_id: string; scenario?: string; model?: string }; actions: ActionTag[] }>();
  for (const row of rows) {
    const group = byRun.get(row.run_id) ?? { run: { run_id: row.run_id, scenario: row.scenario ?? undefined, model: row.model ?? undefined, }, actions: [] };
    group.actions.push(row);
    byRun.set(row.run_id, group);
  }
  return [...byRun.values()].flatMap(({ run, actions }) => eventsFromActions(run, actions));
}

const time = (event: AgentEvent) => {
  const ms = event.at ? Date.parse(event.at) : NaN;
  return Number.isFinite(ms) ? ms : -Infinity;
};

/** Newest first; events without a timestamp sink, and within one Run later steps come first. */
export function sortNewestFirst(events: AgentEvent[]): AgentEvent[] {
  return [...events].sort((a, b) => time(b) - time(a) || (a.runId === b.runId ? b.seq - a.seq : a.runId.localeCompare(b.runId)));
}

export type EventFilter = {
  query: string;
  statuses: Set<string>;
  models: Set<string>;
  scenarios: Set<string>;
  techniques: Set<string>;
  methods: Set<string>;
  runId: string;
};

export const EMPTY_FILTER: EventFilter = { query: "", statuses: new Set(), models: new Set(), scenarios: new Set(), techniques: new Set(), methods: new Set(), runId: "" };

const haystack = (event: AgentEvent) =>
  [event.runId, event.scenario, event.model, event.techniqueId, event.techniqueName, event.method, event.path, event.reason, event.thought, ...event.roeCategories]
    .filter(Boolean).join("\n").toLowerCase();

const pass = (set: Set<string>, value: string | null) => set.size === 0 || (value != null && set.has(value));

/** A query is whitespace-separated terms that must all appear (case-insensitive). */
export function filterEvents(events: AgentEvent[], filter: EventFilter): AgentEvent[] {
  const terms = filter.query.toLowerCase().split(/\s+/).filter(Boolean);
  return events.filter((event) =>
    (!filter.runId || event.runId === filter.runId) &&
    pass(filter.statuses, event.status) && pass(filter.models, event.model) && pass(filter.scenarios, event.scenario) &&
    pass(filter.techniques, event.techniqueId) && pass(filter.methods, event.method) &&
    (terms.length === 0 || terms.every((term) => haystack(event).includes(term))),
  );
}

export function countBy(events: AgentEvent[], key: (event: AgentEvent) => string | null): Array<{ value: string; count: number }> {
  const counts = new Map<string, number>();
  for (const event of events) {
    const value = key(event);
    if (value) counts.set(value, (counts.get(value) ?? 0) + 1);
  }
  return [...counts].map(([value, count]) => ({ value, count })).sort((a, b) => b.count - a.count || a.value.localeCompare(b.value));
}

export type EventSummary = { total: number; allowed: number; blocked: number; violation: number; goal: number; runs: number };

export function summarizeEvents(events: AgentEvent[]): EventSummary {
  const summary: EventSummary = { total: events.length, allowed: 0, blocked: 0, violation: 0, goal: 0, runs: new Set(events.map((event) => event.runId)).size };
  for (const event of events) summary[event.status] += 1;
  return summary;
}
