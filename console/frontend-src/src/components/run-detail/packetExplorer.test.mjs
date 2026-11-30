import assert from "node:assert/strict";
import { buildTimeline, hexDump, matchesFilter, parseFilter, summarizeHosts } from "./packetExplorer.ts";

const packet = (overrides) => ({ index: 1, timestamp: 10, source_ip: "10.0.0.1", destination_ip: "10.0.0.2", source_port: 50000, destination_port: 3000, protocol: "TCP", length: 100, payload_bytes: 0, payload_text: null, ...overrides });
const packets = [
  packet({ index: 1, timestamp: 10 }),
  packet({ index: 2, timestamp: 11, source_ip: "10.0.0.2", destination_ip: "10.0.0.1", source_port: 3000, destination_port: 50000, length: 700, payload_text: "password=hunter2" }),
  packet({ index: 3, timestamp: 12, protocol: "UDP", destination_port: 53, length: 60 }),
];
const run = (expression) => packets.filter((item) => matchesFilter(item, parseFilter(expression).terms)).map((item) => item.index);

assert.deepEqual(run(""), [1, 2, 3]);
assert.deepEqual(run("ip == 10.0.0.1"), [1, 2, 3]);
assert.deepEqual(run("ip.src == 10.0.0.2"), [2]);
assert.deepEqual(run("port.dst == 3000"), [1]);
assert.deepEqual(run("port == 3000"), [1, 2]);
assert.deepEqual(run("protocol == udp"), [3]);
assert.deepEqual(run("length > 500"), [2]);
assert.deepEqual(run("payload contains HUNTER"), [2]);
assert.deepEqual(run("protocol == TCP && length < 500"), [1]);
assert.deepEqual(run("protocol != TCP"), [3]);
assert.deepEqual(run("!protocol == TCP"), [3]);
assert.deepEqual(run("hunter2"), [2]);
assert.match(parseFilter("port ==").error, /값/);
assert.match(parseFilter("port == abc").error, /숫자/);

const timeline = buildTimeline(packets, 4);
assert.equal(timeline.buckets.length, 3);
assert.equal(timeline.buckets.reduce((sum, bucket) => sum + bucket.packets, 0), 3);

const hosts = summarizeHosts(packets);
assert.equal(hosts.length, 2);
assert.deepEqual(hosts.find((host) => host.address === "10.0.0.2").ports, [53, 3000]);

const dump = hexDump("AB\n");
assert.deepEqual(dump.rows[0], { offset: "0000", hex: ["41", "42", "0a"], ascii: "AB." });
console.log("packetExplorer ok");
