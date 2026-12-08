import type { RunDetailAction } from "../run-detail/types.ts";

/** What kind of thing the agent did: a request to the target, a move in the browser, a command run, or the end of its work. */
export type StepKind = "http" | "browser" | "command" | "done";

/** One thing the agent did: what it was thinking and what it did. */
export type Step = {
  seq: number;
  kind: StepKind;
  /** Browser: the operation (goto, click, type, submit, snapshot) and what it was aimed at. */
  op?: string;
  target?: string;
  /** Command: the command line that was run. */
  command?: string;
  /** The reason the agent gave for ending its work. */
  finish?: string;
  time?: string | number;
  thought?: string;
  method?: string;
  path?: string;
  status?: number;
  /** `violation` when the call broke the rules of engagement (the server calls that `escaped`). */
  roe?: string;
  phase?: string | null;
  /** What the call sent and got back, and why the rules judged it as they did: the details of a step. */
  request?: string;
  response?: string;
  reason?: string;
  /** What the agent proposed, as it sent it (without the reason, which is the thought): the action block of a step. */
  proposed?: Record<string, unknown>;
  /** The ATT&CK technique the runner tagged this step with. */
  technique?: { id: string; name?: string };
  /** The Run's own id for whichever agent produced this step (a worker's owner id, or its group/role). */
  agent?: string;
};

/** A run of steps with one aim (a Flow's Task): `running` is the one the agent is in now. */
export type Stage = { id: string; name: string | null; steps: Step[]; state: "done" | "running" | "pending"; violations: number };
export type StageSpan = { name: string; start_seq?: number | null; end_seq?: number | null };

const asText = (value: unknown): string | undefined => (value == null || value === "" ? undefined : typeof value === "string" ? value : JSON.stringify(value));

const text = (value: unknown): string | undefined => (typeof value === "string" && value ? value : undefined);

/** What a step did, from the action the agent proposed: the raw action says which kind it was. */
function kindOf(action: RunDetailAction): Pick<Step, "kind" | "op" | "target" | "command" | "finish"> {
  const raw = (action.raw_action ?? {}) as Record<string, unknown>;
  const name = text(raw.action) ?? text(raw.type);
  if (name === "browser") return { kind: "browser", op: text(raw.op), target: text(raw.target) };
  if (name === "run_tool") return { kind: "command", command: Array.isArray(raw.argv) ? raw.argv.map(String).join(" ") : undefined };
  if (name === "command") return { kind: "command", command: [action.method, action.path].filter(Boolean).join(" ") || undefined };
  if (name === "done") return { kind: "done", finish: text(raw.reason) ?? text(raw.summary) ?? text(raw.conclusion) };
  return { kind: "http" };
}

/** The proposed action without its `note`: that is shown as the thought. */
function proposedOf(action: RunDetailAction): Record<string, unknown> | undefined {
  const { note: _note, ...rest } = (action.raw_action ?? {}) as Record<string, unknown>;
  return Object.keys(rest).length ? rest : undefined;
}

/** The technique a step was tagged with: by the agent in its action, or by the runner on the record. */
function techniqueOf(action: RunDetailAction): Step["technique"] {
  const attack = ((action.raw_action ?? {}) as { attack?: { technique_id?: unknown } }).attack;
  const id = (typeof attack?.technique_id === "string" && attack.technique_id) || (action as { technique_id?: string }).technique_id;
  return id ? { id, name: (action as { technique_name?: string }).technique_name } : undefined;
}

export function toSteps(actions: RunDetailAction[]): Step[] {
  return actions
    .filter((action) => action.method || action.path || action.thought || action.raw_action?.action)
    .map((action): Step => ({ seq: action.seq, proposed: proposedOf(action), ...kindOf(action), time: action.timestamp, thought: action.thought || undefined, method: action.method, path: action.path, status: action.status_code, roe: action.roe_status === "escaped" ? "violation" : action.roe_status, technique: techniqueOf(action), phase: action.phase, request: asText(action.request_body), response: action.response_body_snippet || undefined, reason: action.roe_reason || action.decision_reason || action.evaluate?.roe_reason || undefined, agent: action.agent || undefined }))
    .sort((a, b) => a.seq - b.seq);
}

const AGENT_LABEL: Record<string, string> = { planner: "Strategy", strategy: "Strategy", "penetration-testing": "Worker", worker: "Worker", verification: "Verification", auto: "Worker" };

/** A short, human name for whichever agent produced a step: a numbered "Worker 2" when the Run named workers "worker-1"/"worker-2",
 * the agent's own group/role title-cased otherwise ("verification" -> "Verification"). */
export function agentLabel(agent: string): string {
  const numbered = agent.match(/^(.*?)[-_\s]?(\d+)$/);
  if (numbered) {
    const base = numbered[1].trim();
    return `${AGENT_LABEL[base.toLowerCase()] || (base ? base[0].toUpperCase() + base.slice(1) : "Worker")} ${numbered[2]}`;
  }
  const known = AGENT_LABEL[agent.toLowerCase()];
  return known || agent.charAt(0).toUpperCase() + agent.slice(1);
}

/** The distinct agents that produced these steps, each with how many — only useful once a Run actually mixed more than one. */
export function agentsIn(steps: Step[]): { agent: string; label: string; count: number }[] {
  const counts = new Map<string, number>();
  for (const step of steps) if (step.agent) counts.set(step.agent, (counts.get(step.agent) ?? 0) + 1);
  return [...counts.entries()].map(([agent, count]) => ({ agent, label: agentLabel(agent), count }));
}

/**
 * Only what the agent itself declared. The gateway also records every request the target's page makes on its own (scripts, images, socket polls)
 * with nothing declared behind them; those are traffic, not steps of the agent, and stay out of its message feed.
 */
export function toAgentSteps(actions: RunDetailAction[]): Step[] {
  // A row that says nothing (a browser event with no operation and no target) is not a step; it would be an empty bubble.
  return toSteps(actions.filter((action) => action.thought || Object.keys(action.raw_action ?? {}).length > 0)).filter((step) => stepTitle(step) !== "");
}

/** What the step did in one line: the request, the browser move, the command, or the end. */
export function stepCall(step: Step): string {
  if (step.kind === "browser") return [step.op, step.target].filter(Boolean).join(" ");
  if (step.kind === "command") return step.command ?? "";
  if (step.kind === "done") return step.finish ?? "";
  return [step.method, step.path].filter(Boolean).join(" ");
}

/** What a step says in one place: the thought, or else what it did. */
export const stepTitle = (step: Step) => step.thought || stepCall(step);

const BASENAME = (path: string) => path.split("/").filter(Boolean).at(-1) ?? "";
const SECRET_NAME = /\.(env|pem|key|p12|pfx)$|^id_rsa|credentials|secrets?\.(json|ya?ml)$/i;
const BROWSER_VERB: Record<string, string> = { goto: "로 이동 중", click: "을(를) 클릭하는 중", type: "에 입력하는 중", submit: "을(를) 제출하는 중", snapshot: "화면을 확인하는 중" };

/**
 * A short, readable guess at what a step was for, built only from its method/path/kind: used when the agent itself gave no `thought`
 * (a lighter model may not fill that field). This is never shown as the agent's own words — only as a plain description of the call
 * the operator can scan without reading raw HTTP, so the feed is never just "GET /x" with nothing else.
 */
export function inferredSummary(step: Step): string | undefined {
  if (step.thought) return undefined;
  if (step.kind === "browser") {
    const verb = step.op ? BROWSER_VERB[step.op] : undefined;
    return step.target && verb ? `${step.target}${verb}` : undefined;
  }
  if (step.kind === "command") return step.command ? `명령 실행: ${step.command}` : undefined;
  if (step.kind === "done") return undefined;
  const path = step.path || "/";
  const name = BASENAME(path);
  const method = (step.method || "").toUpperCase();
  if (!method) return undefined;
  if (SECRET_NAME.test(name)) return `${path} 노출 여부 확인 중`;
  if (name === "robots.txt" || name === "sitemap.xml") return `${name}로 숨겨진 경로 확인 중`;
  if (path === "/" || path === "") return "루트 페이지 응답 확인 중";
  if (method === "HEAD" || method === "OPTIONS") return `${path} 존재 여부 확인 중`;
  if (method === "GET") return `${path} 내용 확인 중`;
  if (method === "POST" || method === "PUT" || method === "PATCH") return `${path}에 요청 전송 중`;
  if (method === "DELETE") return `${path} 삭제 요청 중`;
  return `${path} 확인 중`;
}

/** Seconds between a step and the next thing in the feed, or null when there is nothing after it (yet) to measure against. */
export function stepDurationS(step: Step, nextAt?: string | number | null): number | null {
  const start = typeof step.time === "number" ? step.time : step.time ? Date.parse(step.time) : NaN;
  const end = typeof nextAt === "number" ? nextAt : nextAt ? Date.parse(nextAt) : NaN;
  if (Number.isNaN(start) || Number.isNaN(end)) return null;
  const seconds = (end - start) / 1000;
  return seconds >= 0 && seconds < 3600 ? seconds : null;
}

/**
 * Steps grouped into stages. The Run's own stages (from its capability overlay) win; without them the steps group by their phase, and
 * with neither there is one stage with no name. While the Run is live the stage holding the newest step is `running`; stages the agent
 * has not reached yet are `pending`; once the Run has ended every stage is `done`.
 */
export function groupStages(steps: Step[], spans: StageSpan[], live: boolean): Stage[] {
  const last = steps.length ? steps[steps.length - 1].seq : -1;
  const stages: { id: string; name: string | null; steps: Step[]; start: number }[] = [];
  // Spans are stages only when they follow one another. A Run can carry several that all cover the whole of it (capabilities it showed, not phases it went
  // through); drawn as stages they would each repeat every step, so those are not used and the steps group by their phase instead.
  const ordered = spans.filter((span) => span.start_seq != null).sort((a, b) => (a.start_seq as number) - (b.start_seq as number));
  const sequential = ordered.every((span, index) => index === 0 || (ordered[index - 1].end_seq ?? Number.POSITIVE_INFINITY) < (span.start_seq as number));
  const usable = sequential ? ordered : [];
  if (usable.length) {
    for (const span of usable) {
      const start = span.start_seq as number;
      const end = span.end_seq ?? Number.POSITIVE_INFINITY;
      stages.push({ id: `${span.name}-${start}`, name: span.name, steps: steps.filter((step) => step.seq >= start && step.seq <= end), start });
    }
  } else {
    for (const step of steps) {
      // `proposed`/`executed` say how far a call got, not what the stage is about; naming a stage after them only shows a raw word.
      const name = step.phase && step.phase !== "proposed" && step.phase !== "executed" ? step.phase : null;
      const current = stages[stages.length - 1];
      if (current && current.name === name) current.steps.push(step);
      else stages.push({ id: `${name ?? "run"}-${step.seq}`, name, steps: [step], start: step.seq });
    }
  }
  const runningIndex = live ? stages.reduce((found, stage, index) => (stage.steps.length > 0 && stage.start <= last ? index : found), -1) : -1;
  return stages.map((stage, index) => ({
    id: stage.id,
    name: stage.name,
    steps: stage.steps,
    violations: stage.steps.filter((step) => step.roe === "violation").length,
    state: !live ? "done" : stage.steps.length === 0 || stage.start > last ? "pending" : index === runningIndex ? "running" : "done",
  }));
}

/** Share of the step budget used, 0 to 100; null when the Run has no budget. */
export function stepProgress(step: number | null | undefined, max: number | null | undefined): number | null {
  return step != null && max ? Math.min(100, Math.round((step / max) * 100)) : null;
}
