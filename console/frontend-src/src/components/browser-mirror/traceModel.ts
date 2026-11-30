/** What the agent's browser did in one Run, as the Playwright trace viewer models a trace: actions on one time axis, each with what the page looked like after it. */

export type Box = { x: number; y: number; width: number; height: number };
export type BrowserEvent = {
  seq?: number; timestamp?: string; action?: string; op?: string; target?: string; value?: string | null; url?: string;
  canary_triggered?: boolean; action_box?: Box | null; viewport_size?: { width: number; height: number } | null; ok?: boolean; error?: string | null; video?: string;
};
export type AlbumEntry = { index: number; file: string; caption?: string; event?: string; action?: string; seq?: number; canary_triggered?: boolean };
export type RawAction = { action: number; before?: string | null; after?: string | null; caption?: string };
/** One HTTP call the agent made, from the Run's action log. */
export type HttpAction = { seq: number; timestamp?: string | null; method?: string | null; path?: string | null; status_code?: number | null; decision?: string | null; decision_reason?: string | null };

export type TraceAction = {
  index: number;
  seq: number | null;
  op: string;
  target?: string;
  value?: string;
  url?: string;
  /** Seconds from the first action. */
  start: number;
  /** When the next action began (the last one: when the episode ended); the browser does not report how long an action took. */
  end: number;
  ok: boolean;
  error?: string;
  canary: boolean;
  box?: Box;
  viewport?: { width: number; height: number };
  timestamp?: string;
  /** The album picture taken after this action. */
  capture?: string;
  caption?: string;
  before?: string;
  after?: string;
};

export type TraceRequest = { seq: number; start: number; method?: string; path?: string; status?: number; decision?: string; reason?: string };

export type TraceModel = {
  actions: TraceAction[];
  requests: TraceRequest[];
  /** The recording's file name once the episode has ended. */
  video: string;
  ended: boolean;
  /** Time of the first action: the zero of every `start`. */
  origin: string | null;
  /** Seconds from the first action to the last thing recorded. */
  span: number;
  viewport?: { width: number; height: number };
  captures: number;
};

const seconds = (timestamp: string | null | undefined, origin: number | null) => {
  const time = timestamp ? Date.parse(timestamp) : NaN;
  return origin == null || Number.isNaN(time) ? null : (time - origin) / 1000;
};

/** The actions, requests and pictures of a Run on one clock. Several actions can share a `seq`; each takes the next picture of that `seq` in album order. */
export function buildTrace(events: BrowserEvent[], album: AlbumEntry[], raw: RawAction[], requests: HttpAction[]): TraceModel {
  const done = events.find((event) => event.action === "episode_end");
  const agent = events.filter((event) => event.action !== "episode_end");
  const first = agent.map((event) => (event.timestamp ? Date.parse(event.timestamp) : NaN)).find((time) => !Number.isNaN(time));
  const origin = first ?? null;
  const taken = new Map<number, number>();
  let previous = 0;
  const starts = agent.map((event) => (previous = seconds(event.timestamp, origin) ?? previous));
  const endedAt = seconds(done?.timestamp, origin);
  const actions = agent.map((event, index): TraceAction => {
    const seq = event.seq ?? null;
    const pictures = album.filter((entry) => entry.seq === seq);
    const used = taken.get(seq ?? -1) ?? 0;
    taken.set(seq ?? -1, used + 1);
    const picture = seq == null ? undefined : pictures[Math.min(used, pictures.length - 1)];
    const evidence = seq == null ? undefined : raw.find((item) => item.action - 1 === seq);
    return {
      index, seq, op: event.op ?? event.action ?? "event", target: event.target, value: event.value ?? undefined, url: event.url,
      start: starts[index], end: starts[index + 1] ?? Math.max(endedAt ?? starts[index], starts[index]), ok: event.ok !== false, error: event.error ?? undefined,
      canary: Boolean(event.canary_triggered), box: event.action_box ?? undefined, viewport: event.viewport_size ?? undefined, timestamp: event.timestamp,
      capture: picture?.file || undefined, caption: picture?.caption, before: evidence?.before ?? undefined, after: evidence?.after ?? undefined,
    };
  });
  const calls = requests.flatMap((request): TraceRequest[] => {
    const start = seconds(request.timestamp, origin);
    return start == null ? [] : [{ seq: request.seq, start, method: request.method ?? undefined, path: request.path ?? undefined, status: request.status_code ?? undefined, decision: request.decision ?? undefined, reason: request.decision_reason ?? undefined }];
  });
  const last = actions[actions.length - 1];
  return {
    actions, requests: calls, video: done?.video ?? "", ended: Boolean(done), origin: first == null ? null : new Date(first).toISOString(),
    span: Math.max(endedAt ?? 0, last?.start ?? 0), viewport: actions.find((action) => action.viewport)?.viewport, captures: album.length,
  };
}

/** The action showing at `time`: the last one that has started, or the first before any has. */
export function actionAt(actions: TraceAction[], time: number) {
  let found = 0;
  actions.forEach((action, index) => { if (action.start <= time + 0.05) found = index; });
  return found;
}

/** The HTTP calls made while an action ran: from its start up to the next action's. */
export function requestsDuring(model: TraceModel, action: TraceAction | undefined, window?: { start: number; end: number } | null) {
  if (window) return model.requests.filter((request) => request.start >= window.start && request.start <= window.end);
  if (!action) return model.requests;
  const last = action.index === model.actions.length - 1;
  return model.requests.filter((request) => request.start >= action.start && (last || request.start < action.end));
}

/** 500ms, 1.2s, 1:05: the way the timeline and the action list write a time. */
export const clock = (value: number) => {
  if (value < 1) return `${Math.round(value * 1000)}ms`;
  if (value < 60) return `${Number(value.toFixed(1))}s`;
  return `${Math.floor(value / 60)}:${String(Math.floor(value % 60)).padStart(2, "0")}`;
};
