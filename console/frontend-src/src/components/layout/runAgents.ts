/** The agents of a Run as its event log names them, in the order the product lists them; the one that acted last is the one marked live. */
export const AGENT_LABELS: Record<string, string> = {
  auto: "Auto",
  "penetration-testing": "Penetration Testing",
  "report-writer": "Report writer",
  "vulnerability-best": "Vulnerability Best",
};

export type AgentEvent = { agent_group?: string | null; worker_role?: string | null; role?: string | null };

const idOf = (event: AgentEvent) => event.agent_group || event.worker_role || event.role || "auto";

export function agentsOf(events: AgentEvent[]): { ids: string[]; latest: string | null } {
  const order = Object.keys(AGENT_LABELS);
  const rank = (id: string) => { const at = order.indexOf(id); return at < 0 ? order.length : at; };
  const ids = [...new Set(events.map(idOf))].sort((a, b) => rank(a) - rank(b));
  return { ids, latest: events.length ? idOf(events[events.length - 1]) : null };
}
