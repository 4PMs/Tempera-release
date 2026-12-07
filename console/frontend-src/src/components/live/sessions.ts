/** One record of the Agent's event log (GET /api/runs/{id}/agent-events), as far as the session switcher reads it. */
export type AgentRecord = {
  session_id?: string | null; role?: string | null; intent_id?: string | null; timestamp?: string | null;
  action?: unknown; intent?: unknown; reason?: unknown; error_type?: unknown; event?: unknown;
};

/** A Run with several Workers reads as one shuffled feed; its events are grouped the way the finished Run's analysis groups them. */
export const sessionKey = (record: AgentRecord): string =>
  record.session_id || (record.role === "planner" ? "planner" : record.intent_id ? `worker:${record.intent_id}` : "main");

/** The label of a session: Planner, the main agent, or one Worker with its Intent (`say` translates the fixed words). */
export function sessionLabel(key: string, say: (text: string) => string = (text) => text): string {
  if (key === "planner") return "Planner";
  if (key === "main") return say("기본 Agent");
  return key.startsWith("worker:") ? `Worker · ${key.slice(7)}` : key;
}
const rank = (key: string) => (key === "planner" ? 0 : key === "main" ? 1 : 2);

export function groupSessions(records: AgentRecord[]): [string, AgentRecord[]][] {
  const grouped = new Map<string, AgentRecord[]>();
  for (const record of records) {
    const key = sessionKey(record);
    const list = grouped.get(key);
    if (list) list.push(record); else grouped.set(key, [record]);
  }
  return [...grouped.entries()].sort((a, b) => rank(a[0]) - rank(b[0]) || a[0].localeCompare(b[0]));
}

/** One line for a record: the action, else what the Intent, reason, error or event says. */
export function summaryOf(record: AgentRecord): string {
  const action = record.action;
  if (action && typeof action === "object") {
    const item = action as Record<string, unknown>;
    const parts = [item.method, item.path || item.url, item.action].filter((part): part is string => typeof part === "string" && part !== "");
    if (parts.length) return parts.join(" ");
  }
  for (const value of [record.intent, record.reason, record.error_type, record.event]) if (typeof value === "string") return value;
  return "";
}

/** The records of a page of `agent-events?cursor=`, and the cursor to ask for next. */
export function readPage(body: unknown, cursor: number): { records: AgentRecord[]; cursor: number } {
  const page = (body ?? {}) as { records?: { record?: AgentRecord | null }[]; cursor?: number };
  const records = Array.isArray(page.records) ? page.records.map((row) => row.record).filter((row): row is AgentRecord => Boolean(row)) : [];
  return { records, cursor: typeof page.cursor === "number" && page.cursor > cursor ? page.cursor : cursor };
}
