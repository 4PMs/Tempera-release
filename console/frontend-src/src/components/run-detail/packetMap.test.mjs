import assert from "node:assert/strict";
import { buildMap, edgeWidth, layoutMap, nodeBox, radiusOf } from "./packetMap.ts";

const flow = (source, destination, protocol, packets, bytes) => ({ source, destination, protocol, packets, bytes });
const flows = [
  flow("10.10.30.10:51000", "10.10.20.10:8080", "TCP", 10, 1000),
  flow("10.10.20.10:52000", "10.10.10.100:3000", "TCP", 8, 800),
  flow("10.10.30.10:51001", "10.10.20.10:8080", "TCP", 2, 200),
  flow("10.10.30.10", "10.10.10.100", "ICMP", 1, 64),
];
const packets = [{ source_ip: "10.10.30.10", destination_ip: "10.10.20.10", payload_text: "GET /" }, { source_ip: "10.10.20.10", destination_ip: "10.10.30.10" }];
const map = buildMap(flows, packets);

// the lower-port side is the server; flows of one pair merge into one connection with one item per protocol/port
const c = (id) => map.connections.find((x) => x.id === id);
assert.equal(c("10.10.30.10|10.10.20.10").packets, 12);
assert.equal(c("10.10.30.10|10.10.20.10").items.length, 1);
assert.equal(c("10.10.30.10|10.10.20.10").plaintext, 1, "plaintext packets are counted for the pair");
assert.equal(c("10.10.30.10|10.10.10.100").items[0].protocol, "ICMP", "a portless flow still links its hosts");
assert.equal(map.connections[0].bytes, 1200, "connections come busiest first");

// roles: the gateway both receives and opens connections
const role = (id) => map.hosts.find((h) => h.id === id).role;
assert.deepEqual([role("10.10.30.10"), role("10.10.20.10"), role("10.10.10.100")], ["client", "both", "server"]);
assert.equal(map.hosts.find((h) => h.id === "10.10.20.10").degree, 2);
assert.equal(map.hosts.find((h) => h.id === "10.10.20.10").plaintext, 1);
assert.equal(buildMap([flow("no-ip:80", "other:12", "TCP", 1, 1)], []).hosts[0].role, "unknown", "a name that is not an address has no role");
assert.deepEqual(buildMap([], []), { hosts: [], connections: [] });

// size: monotone in traffic, bounded
assert.ok(radiusOf(0, 100) < radiusOf(50, 100) && radiusOf(50, 100) < radiusOf(100, 100));
assert.equal(radiusOf(100, 100), 12 + 22);
assert.ok(edgeWidth(1, 100) < edgeWidth(100, 100));
assert.equal(nodeBox(30).h, 100);

// layout: initiators left of the hosts they reach, every host placed
const { layout, radius } = layoutMap(map, "bytes");
const x = (id) => layout.nodes.get(id).x;
assert.equal(layout.nodes.size, 3);
assert.ok(x("10.10.30.10") < x("10.10.20.10") && x("10.10.20.10") < x("10.10.10.100"));
assert.ok(radius.get("10.10.20.10") >= radius.get("10.10.10.100"), "the busier host is no smaller");
console.log("ok packetMap");
