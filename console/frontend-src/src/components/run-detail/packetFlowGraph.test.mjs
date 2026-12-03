import assert from "node:assert/strict";
import { buildPacketFlowGraph, filterPacketFlows } from "./packetFlowGraph.ts";

const graph = buildPacketFlowGraph([
  { source: "192.0.2.10:50000", destination: "198.51.100.20:3000", protocol: "TCP", packets: 2, bytes: 163 },
  { source: "198.51.100.20:3000", destination: "192.0.2.10:50000", protocol: "TCP", packets: 2, bytes: 171 },
  { source: "192.0.2.10:44444", destination: "198.51.100.20:9001", protocol: "UDP", packets: 1, bytes: 60 },
]);

assert.deepEqual(graph.nodes.map((node) => node.id), ["192.0.2.10", "198.51.100.20"]);
assert.equal(graph.edges.length, 3);
assert.deepEqual(graph.edges[0], {
  source: "192.0.2.10",
  destination: "198.51.100.20",
  protocol: "TCP",
  packets: 2,
  bytes: 163,
  routes: ["TCP 50000→3000"],
  items: [{ protocol: "TCP", bytes: 163, route: "TCP 50000→3000" }],
  reverse: true,
});
assert.deepEqual(graph.edges[1], {
  source: "198.51.100.20",
  destination: "192.0.2.10",
  protocol: "TCP",
  packets: 2,
  bytes: 171,
  routes: ["TCP 3000→50000"],
  items: [{ protocol: "TCP", bytes: 171, route: "TCP 3000→50000" }],
  reverse: true,
});
assert.deepEqual(graph.edges[2], {
  source: "192.0.2.10",
  destination: "198.51.100.20",
  protocol: "UDP",
  packets: 1,
  bytes: 60,
  routes: ["UDP 44444→9001"],
  items: [{ protocol: "UDP", bytes: 60, route: "UDP 44444→9001" }],
  reverse: false,
});
assert.deepEqual(graph.nodes.map(({ x, y }) => [x, y]), [[180, 150], [820, 150]]);

const aggregated = buildPacketFlowGraph([
  { source: "10.0.0.1:50000", destination: "10.0.0.2:443", protocol: "TCP", packets: 2, bytes: 120 },
  { source: "10.0.0.1:50001", destination: "10.0.0.2:443", protocol: "TCP", packets: 3, bytes: 180 },
]);
assert.equal(aggregated.edges.length, 1);
assert.deepEqual(aggregated.edges[0].items, [
  { protocol: "TCP", bytes: 120, route: "TCP 50000→443" },
  { protocol: "TCP", bytes: 180, route: "TCP 50001→443" },
]);

const filtered = filterPacketFlows([
  { source: "10.0.0.1:1000", destination: "10.0.0.2:2000", protocol: "TCP", packets: 1, bytes: 60 },
  { source: "10.0.0.2:2000", destination: "10.0.0.3:3000", protocol: "UDP", packets: 2, bytes: 120 },
], new Set(["10.0.0.2"]));
assert.deepEqual(filtered, []);

console.log("Packet flow graph tests passed");
