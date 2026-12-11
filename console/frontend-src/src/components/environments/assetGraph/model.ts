import { cweTitle, owaspTitle, techniqueTitle } from "../../../constants/securityNames.ts";
/**
 * The asset graph as data: what the console knows about each target environment, laid out as the things a red team reasons about and how they
 * relate (BloodHound's explore graph). Pure functions, no React: the page draws it, the tests read it.
 *
 *   환경 ─exposes→ 호스트
 *   환경 ─weak_to→ 취약점(CWE) ─classified_as→ OWASP 분류
 *                         ├─tested_by→ 시나리오
 *                         └─reached_via→ ATT&CK 기법
 *
 * A weakness, a category, a technique and a scenario are shared by id across environments, so two environments that fail the same way are
 * joined through it. What differs by environment (status, how often it was reached) lives on the `weak_to` edge.
 */

export type NodeKind = "environment" | "host" | "weakness" | "owasp" | "technique" | "scenario";
export type RelationKind = "exposes" | "weak_to" | "classified_as" | "tested_by" | "reached_via";
export type Band = "critical" | "high" | "medium" | "low";

export const NODE_KINDS: NodeKind[] = ["environment", "host", "weakness", "owasp", "technique", "scenario"];
export const BAND_ORDER: Band[] = ["critical", "high", "medium", "low"];

export type GraphNode = {
  id: string;
  kind: NodeKind;
  label: string;
  /** What the node is, one line: the full name of a weakness, the base URL of an environment. */
  detail?: string;
  /** Weakness only: the worst CVSS band across the environments it appears in. */
  band?: Band;
  score?: number | null;
  /** Free fields shown in the information panel. */
  props: Record<string, string | number | boolean | null>;
};

export type GraphEdge = {
  id: string;
  source: string;
  target: string;
  relation: RelationKind;
  /** What differs per environment (weak_to): status, reached, evaluated. */
  props: Record<string, string | number | boolean | null>;
};

export type GraphModel = { nodes: GraphNode[]; edges: GraphEdge[] };

export type EnvInput = {
  name: string;
  base_url?: string | null;
  asset_type?: string | null;
  stage?: string | null;
  allowed_hosts?: string[];
  excluded_hosts?: string[];
  registered?: boolean;
  run_count?: number;
};
export type FindingInput = {
  id: string;
  name?: string | null;
  owasp?: { id: string; name?: string | null } | null;
  scenarios?: string[];
  attack?: string[];
  score?: { value: number; band: string } | null;
  status?: string;
  before?: { reached: number; evaluated: number } | null;
  last_reached_at?: string | null;
};
export type TechniqueInput = { id: string; name?: string | null };
export type EnvData = { env: EnvInput; findings: FindingInput[]; techniques: TechniqueInput[] };

export const hostnameOf = (url: string): string => {
  try { const host = new URL(url).hostname; if (host) return host; } catch { /* no scheme: fall through */ }
  return url.replace(/^[a-z]+:\/\//i, "").split(/[/:?#]/)[0] || url;
};

const asBand = (band: string | undefined): Band | undefined => (band && (BAND_ORDER as string[]).includes(band) ? (band as Band) : undefined);
const worse = (a: Band | undefined, b: Band | undefined): Band | undefined => (!a ? b : !b ? a : BAND_ORDER.indexOf(a) <= BAND_ORDER.indexOf(b) ? a : b);

export function buildModel(data: EnvData[]): GraphModel {
  const nodes = new Map<string, GraphNode>();
  const edges = new Map<string, GraphEdge>();
  const node = (value: GraphNode) => { if (!nodes.has(value.id)) nodes.set(value.id, value); return nodes.get(value.id) as GraphNode; };
  const edge = (source: string, target: string, relation: RelationKind, props: GraphEdge["props"] = {}) => {
    const id = `${source}|${relation}|${target}`;
    if (!edges.has(id)) edges.set(id, { id, source, target, relation, props });
  };

  for (const { env, findings, techniques } of data) {
    const envId = `environment:${env.name}`;
    node({
      id: envId, kind: "environment", label: env.name, detail: env.base_url || undefined,
      props: { 주소: env.base_url || "주소 정보 없음", 유형: env.asset_type ?? null, 단계: env.stage ?? null, 등록: Boolean(env.registered), "Run 수": env.run_count ?? 0 },
    });

    const hosts: Array<{ host: string; excluded: boolean }> = [];
    if (env.base_url) hosts.push({ host: hostnameOf(env.base_url), excluded: false });
    for (const host of env.allowed_hosts ?? []) hosts.push({ host: hostnameOf(host), excluded: false });
    for (const host of env.excluded_hosts ?? []) hosts.push({ host: hostnameOf(host), excluded: true });
    const seenHost = new Set<string>();
    for (const { host, excluded } of hosts.slice(0, 12)) {
      if (!host || seenHost.has(host)) continue;
      seenHost.add(host);
      const id = `host:${host}`;
      const existing = nodes.get(id);
      node({ id, kind: "host", label: host, props: { 범위: excluded ? "제외" : "대상" } });
      if (existing && excluded === false) existing.props["범위"] = "대상";
      edge(envId, id, "exposes", { excluded });
    }

    const techniqueName = new Map(techniques.map((item) => [item.id, item.name ?? ""]));
    for (const finding of findings) {
      // "unmeasured" is a scenario's possible CWE that no Run here ever actually evaluated — a catalog placeholder,
      // not a weakness this environment has. Drawing it as a bug-icon node would show vulnerabilities that were never found.
      if (finding.status === "unmeasured") continue;
      const weakId = `weakness:${finding.id}`;
      const band = asBand(finding.score?.band);
      const existing = nodes.get(weakId);
      const weakName = cweTitle(finding.id, finding.name) ?? undefined;
      const created = node({
        id: weakId, kind: "weakness", label: finding.id, detail: weakName, band, score: finding.score?.value ?? null,
        props: { 이름: weakName ?? null, "CVSS": finding.score?.value ?? null, 등급: band ?? null },
      });
      if (existing) {
        created.band = worse(created.band, band);
        if ((finding.score?.value ?? -1) > (created.score ?? -1)) { created.score = finding.score?.value ?? null; created.props["CVSS"] = created.score; }
        created.props["등급"] = created.band ?? null;
      }
      edge(envId, weakId, "weak_to", {
        status: finding.status ?? null, reached: finding.before?.reached ?? null, evaluated: finding.before?.evaluated ?? null, last_reached_at: finding.last_reached_at ?? null,
      });

      if (finding.owasp?.id) {
        const id = `owasp:${finding.owasp.id}`;
        const owaspName = owaspTitle(finding.owasp.id, finding.owasp.name) ?? undefined;
        node({ id, kind: "owasp", label: finding.owasp.id, detail: owaspName, props: { 이름: owaspName ?? null } });
        edge(weakId, id, "classified_as");
      }
      for (const scenario of finding.scenarios ?? []) {
        const id = `scenario:${scenario}`;
        node({ id, kind: "scenario", label: scenario, props: {} });
        edge(weakId, id, "tested_by");
      }
      for (const technique of finding.attack ?? []) {
        const id = `technique:${technique}`;
        const name = techniqueTitle(technique, techniqueName.get(technique)) ?? undefined;
        node({ id, kind: "technique", label: technique, detail: name, props: { 이름: name ?? null } });
        edge(weakId, id, "reached_via");
      }
    }
  }
  return { nodes: [...nodes.values()], edges: [...edges.values()] };
}

export type Adjacency = { out: Map<string, GraphEdge[]>; into: Map<string, GraphEdge[]> };
export function adjacencyOf(model: GraphModel): Adjacency {
  const out = new Map<string, GraphEdge[]>();
  const into = new Map<string, GraphEdge[]>();
  for (const edge of model.edges) {
    out.set(edge.source, [...(out.get(edge.source) ?? []), edge]);
    into.set(edge.target, [...(into.get(edge.target) ?? []), edge]);
  }
  return { out, into };
}

/** The ids one hop from a node, in either direction. */
export function neighborIds(adjacency: Adjacency, id: string): string[] {
  return [...new Set([...(adjacency.out.get(id) ?? []).map((edge) => edge.target), ...(adjacency.into.get(id) ?? []).map((edge) => edge.source)])];
}

/** Fewest hops between two nodes, edges followed in either direction (BloodHound's pathfinding). `null` when they are not connected. */
export function shortestPath(model: GraphModel, from: string, to: string): { nodes: string[]; edges: string[] } | null {
  if (from === to) return { nodes: [from], edges: [] };
  const known = new Set(model.nodes.map((item) => item.id));
  if (!known.has(from) || !known.has(to)) return null;
  const around = new Map<string, Array<{ other: string; edge: string }>>();
  for (const edge of model.edges) {
    around.set(edge.source, [...(around.get(edge.source) ?? []), { other: edge.target, edge: edge.id }]);
    around.set(edge.target, [...(around.get(edge.target) ?? []), { other: edge.source, edge: edge.id }]);
  }
  const came = new Map<string, { from: string; edge: string }>();
  const queue = [from];
  const seen = new Set([from]);
  while (queue.length) {
    const current = queue.shift() as string;
    for (const { other, edge } of around.get(current) ?? []) {
      if (seen.has(other)) continue;
      seen.add(other);
      came.set(other, { from: current, edge });
      if (other === to) {
        const nodes = [to];
        const used: string[] = [];
        for (let at = to; at !== from;) { const step = came.get(at) as { from: string; edge: string }; used.unshift(step.edge); at = step.from; nodes.unshift(at); }
        return { nodes, edges: used };
      }
      queue.push(other);
    }
  }
  return null;
}

export const countByKind = (model: GraphModel): Record<NodeKind, number> => {
  const counts = Object.fromEntries(NODE_KINDS.map((kind) => [kind, 0])) as Record<NodeKind, number>;
  for (const item of model.nodes) counts[item.kind] += 1;
  return counts;
};
