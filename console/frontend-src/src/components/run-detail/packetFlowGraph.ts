export type PacketFlow = { source: string; destination: string; protocol: string; packets: number; bytes: number };
export type FlowNode = { id: string; ports: string[]; x: number; y: number };
export type FlowEdge = {
  source: string;
  destination: string;
  protocol: string;
  packets: number;
  bytes: number;
  routes: string[];
  items: { protocol: string; bytes: number; route: string }[];
  reverse: boolean;
};

export function filterPacketFlows(flows: PacketFlow[], hiddenHosts: Set<string>): PacketFlow[] {
  return flows.filter((flow) => {
    const source = endpoint(flow.source).host;
    const destination = endpoint(flow.destination).host;
    return !hiddenHosts.has(source) && !hiddenHosts.has(destination);
  });
}

const endpoint = (value: string) => {
  const separator = value.lastIndexOf(":");
  if (separator < 0) return { host: value, port: "" };
  return { host: value.slice(0, separator), port: value.slice(separator + 1) };
};

const positions = (count: number): [number, number][] => {
  if (count === 1) return [[500, 150]];
  if (count === 2) return [[180, 150], [820, 150]];
  if (count === 3) return [[180, 85], [820, 85], [500, 245]];
  if (count === 4) return [[180, 80], [820, 80], [820, 240], [180, 240]];
  const radiusX = count > 10 ? 420 : 350;
  const radiusY = count > 10 ? 125 : 105;
  return Array.from({ length: count }, (_, index) => {
    const angle = -Math.PI / 2 + index * (Math.PI * 2 / count);
    return [500 + Math.cos(angle) * radiusX, 160 + Math.sin(angle) * radiusY];
  });
};

export function buildPacketFlowGraph(flows: PacketFlow[]): { nodes: FlowNode[]; edges: FlowEdge[] } {
  const ports = new Map<string, Set<string>>();
  const directed = new Map<string, Omit<FlowEdge, "reverse">>();

  for (const flow of flows) {
    const source = endpoint(flow.source);
    const destination = endpoint(flow.destination);
    if (!ports.has(source.host)) ports.set(source.host, new Set());
    if (!ports.has(destination.host)) ports.set(destination.host, new Set());
    if (source.port) ports.get(source.host)?.add(source.port);
    if (destination.port) ports.get(destination.host)?.add(destination.port);

    const key = `${source.host}\u0000${destination.host}\u0000${flow.protocol}`;
    const current = directed.get(key) ?? {
      source: source.host,
      destination: destination.host,
      protocol: flow.protocol,
      packets: 0,
      bytes: 0,
      routes: [],
      items: [],
    };
    current.packets += flow.packets;
    current.bytes += flow.bytes;
    const route = `${flow.protocol} ${source.port || "*"}→${destination.port || "*"}`;
    if (!current.routes.includes(route)) current.routes.push(route);
    current.items.push({ protocol: flow.protocol, bytes: flow.bytes, route });
    directed.set(key, current);
  }

  const coordinates = positions(ports.size);
  const nodes = [...ports.entries()].map(([id, values], index) => ({
    id,
    ports: [...values].sort((left, right) => Number(left) - Number(right)),
    x: coordinates[index][0],
    y: coordinates[index][1],
  }));
  const edges = [...directed.values()].map((edge) => ({
    ...edge,
    reverse: directed.has(`${edge.destination}\u0000${edge.source}\u0000${edge.protocol}`),
  }));
  return { nodes, edges };
}
