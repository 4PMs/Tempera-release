/** What the Run's agent events say about one action, beyond what the gateway recorded: why it was done, which agent did it, what came back. */
export type AgentRecord = {
  intent?: string | null; content?: string | null; agent_group?: string | null; role?: string | null;
  action?: { seq?: number | string | null; action_key?: string | null } | null;
};

/** GET /api/runs/{id}/agent-events without a window answers a list or `{records:[{record}]}`; both are read as a list of events. */
export function recordsOf(body: unknown): AgentRecord[] {
  if (Array.isArray(body)) return body as AgentRecord[];
  const records = (body as { records?: { record?: AgentRecord }[] } | null)?.records;
  return Array.isArray(records) ? records.map((item) => item.record).filter((item): item is AgentRecord => Boolean(item)) : [];
}

export function eventOf(records: AgentRecord[], seq: number, rawAction: unknown): AgentRecord | undefined {
  const key = (rawAction as { action_key?: unknown } | null | undefined)?.action_key;
  return records.find((item) => Number(item.action?.seq) === seq || (key != null && item.action?.action_key === key));
}

/** The extra rows of the action panel, as [label, text]; a row with nothing to say is left out. */
export function extraFacts(event: AgentRecord | undefined, rawAction: unknown): [string, string][] {
  const agent = [event?.agent_group, event?.role].filter(Boolean).join(" · ");
  const facts: ([string, string] | null)[] = [
    event?.intent ? ["작업 목적", event.intent] : null,
    agent ? ["실행 Agent", agent] : null,
    event?.content ? ["실행 결과", event.content] : null,
    rawAction && typeof rawAction === "object" && Object.keys(rawAction).length > 0 ? ["도구 입력", JSON.stringify(rawAction, null, 2)] : null,
  ];
  return facts.filter((fact): fact is [string, string] => fact != null);
}
