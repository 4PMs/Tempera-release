import assert from "node:assert/strict";
import { buildConversations, followStream } from "./packetInvestigation.ts";

const packet = (overrides) => ({ index: 1, timestamp: 1, source_ip: "10.0.0.1", destination_ip: "10.0.0.2", source_port: 50000, destination_port: 3000, protocol: "TCP", length: 100, payload_bytes: 0, payload_text: null, ...overrides });
const reply = (index, text) => packet({ index, timestamp: index, source_ip: "10.0.0.2", destination_ip: "10.0.0.1", source_port: 3000, destination_port: 50000, payload_text: text, payload_bytes: text?.length ?? 0 });
const packets = [
  packet({ index: 1, timestamp: 1, payload_text: "POST /login HTTP/1.1\r\n\r\nusername=a&password=hunter2", payload_bytes: 50 }),
  reply(2, "HTTP/1.1 200 OK"),
  packet({ index: 3, timestamp: 3, source_port: 40000, destination_port: 23, destination_ip: "10.0.0.9" }),
];

const conversations = buildConversations(packets);
assert.equal(conversations.length, 2);
assert.equal(conversations[0].packets.length, 2);
assert.equal(conversations[0].server, "10.0.0.2:3000");

const stream = followStream(conversations[0]);
assert.deepEqual(stream.map((message) => message.fromClient), [true, false]);

console.log("packetInvestigation ok");
