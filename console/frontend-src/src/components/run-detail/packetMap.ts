import { layoutDag } from "../ui/graph/dagreLayout.ts";
import { isAddress } from "./labTopology.ts";
import type { PacketFlow } from "./packetFlowGraph.ts";
import type { NodeRole } from "./packetPalette.ts";
import type { PacketCapturePacket } from "./types.ts";

/**
 * The connections graph's data, with no drawing: who talked to whom (hosts and the connections between them),
 * how big each node is, and where it sits. The lower-port side of a flow is the server.
 */

export type Item = { protocol: string; port?: number; packets: number; bytes: number };
export type Connection = { id: string; client: string; server: string; packets: number; bytes: number; items: Item[]; plaintext: number };
/** `role` is who opens connections; it also steers the layout (initiators left, responders right). */
export type Host = { id: string; role: NodeRole; packets: number; bytes: number; ports: Set<number>; degree: number; plaintext: number };
export type Metric = "bytes" | "packets";
export type PacketMap = { hosts: Host[]; connections: Connection[] };

const split = (label: string) => {
  const at = label.lastIndexOf(":");
  const port = at >= 0 ? Number(label.slice(at + 1)) : NaN;
  return Number.isNaN(port) ? { host: label, port: undefined } : { host: label.slice(0, at), port };
};
const pairKey = (a: string, b: string) => (a < b ? `${a}|${b}` : `${b}|${a}`);

export function buildMap(flows: PacketFlow[], packets: PacketCapturePacket[]): PacketMap {
  const plaintextPairs = new Map<string, number>();
  const plaintextHosts = new Map<string, number>();
  for (const packet of packets) {
    if (!packet.payload_text || !packet.source_ip || !packet.destination_ip) continue;
    const key = pairKey(packet.source_ip, packet.destination_ip);
    plaintextPairs.set(key, (plaintextPairs.get(key) ?? 0) + 1);
    for (const ip of [packet.source_ip, packet.destination_ip]) plaintextHosts.set(ip, (plaintextHosts.get(ip) ?? 0) + 1);
  }

  const connections = new Map<string, Connection>();
  const hosts = new Map<string, Host>();
  // Roles come from flows with ports; ICMP and other portless flows only fill in hosts nothing else describes.
  const roles = new Map<string, { client: boolean; server: boolean }>();
  const weakRoles = new Map<string, { client: boolean; server: boolean }>();
  const host = (id: string): Host => {
    const value = hosts.get(id) ?? { id, role: "client", packets: 0, bytes: 0, ports: new Set<number>(), degree: 0, plaintext: plaintextHosts.get(id) ?? 0 };
    hosts.set(id, value);
    return value;
  };

  for (const flow of flows) {
    const a = split(flow.source);
    const b = split(flow.destination);
    const serverIsB = a.port == null || b.port == null ? b.port != null || a.port == null : b.port <= a.port;
    const [client, server] = serverIsB ? [a, b] : [b, a];
    for (const side of [client.host, server.host]) { host(side).packets += flow.packets; host(side).bytes += flow.bytes; }
    if (server.port != null) host(server.host).ports.add(server.port);
    const target = a.port != null && b.port != null ? roles : weakRoles;
    target.set(client.host, { client: true, server: target.get(client.host)?.server ?? false });
    target.set(server.host, { client: target.get(server.host)?.client ?? false, server: true });

    const id = `${client.host}|${server.host}`;
    const connection = connections.get(id) ?? { id, client: client.host, server: server.host, packets: 0, bytes: 0, items: [], plaintext: plaintextPairs.get(pairKey(client.host, server.host)) ?? 0 };
    connection.packets += flow.packets;
    connection.bytes += flow.bytes;
    const item = connection.items.find((candidate) => candidate.protocol === flow.protocol && candidate.port === server.port);
    if (item) { item.packets += flow.packets; item.bytes += flow.bytes; } else connection.items.push({ protocol: flow.protocol, port: server.port, packets: flow.packets, bytes: flow.bytes });
    connections.set(id, connection);
  }

  const list = [...connections.values()].sort((x, y) => y.bytes - x.bytes);
  for (const connection of list) { host(connection.client).degree += 1; host(connection.server).degree += 1; }
  for (const [id, entry] of hosts) {
    const role = roles.get(id) ?? weakRoles.get(id) ?? { client: true, server: false };
    entry.role = !isAddress(id) ? "unknown" : role.client && role.server ? "both" : role.server ? "server" : "client";
  }
  return { hosts: [...hosts.values()], connections: list };
}

export const R_MIN = 12;
export const R_SPAN = 22;
/** A node's radius follows its share of the busiest host's traffic (area-ish: square root). */
export const radiusOf = (value: number, peak: number) => R_MIN + R_SPAN * Math.sqrt(value / Math.max(1, peak));
/** A line's width follows the connection's share of the busiest connection. */
export const edgeWidth = (value: number, peak: number) => 1 + 3.5 * Math.sqrt(value / Math.max(1, peak));

/** The room a node takes: the circle on top and, below it, space for the name and address under it. */
export const nodeBox = (radius: number) => ({ w: Math.max(radius * 2, 132), h: radius * 2 + 40 });

/** dagre puts initiators on the left and the hosts they reach to the right, so the direction reads without arrows. */
export function layoutMap(map: PacketMap, metric: Metric) {
  const peak = Math.max(1, ...map.hosts.map((item) => item[metric]));
  const sized = map.hosts.map((item) => {
    const r = radiusOf(item[metric], peak);
    return { id: item.id, r, ...nodeBox(r) };
  });
  const layout = layoutDag(sized, map.connections.map((connection) => ({ source: connection.client, target: connection.server })), { direction: "LR", nodeGap: 28, rankGap: 150 });
  return { layout, radius: new Map(sized.map((item) => [item.id, item.r])), peak };
}
