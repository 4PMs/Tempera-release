import assert from "node:assert/strict";
import { buildStepEvidence, isAnomaly, issuesOf, verdictOf } from "./agentEvidence.ts";

const BASE = 1_790_000_000;
const AGENT = "10.10.30.10", GATEWAY = "10.10.20.10", TARGET = "10.10.10.100", OUTSIDE = "10.10.99.99";
const packet = (index, from, fromPort, to, toPort, text, timestamp) => ({ index, timestamp, source_ip: from, source_port: fromPort, destination_ip: to, destination_port: toPort, protocol: "TCP", length: 100, payload_bytes: text ? text.length : 0, payload_text: text });
const conversation = (id, clientIp, clientPort, serverIp, serverPort, packets, start, plaintext = packets.filter((p) => p.payload_text).length) => ({
  id, protocol: "TCP", client: `${clientIp}:${clientPort}`, server: `${serverIp}:${serverPort}`, clientIp, serverIp, clientPort, serverPort, start, end: start + 1, packets, bytes: 0, clientBytes: 0, serverBytes: 0, plaintext,
});

const req = (method, path, body = "") => `${method} ${path} HTTP/1.1\r\nHost: x\r\n${body ? "Content-Type: application/json\r\n" : ""}\r\n${body}`;
const res = (status, body = "") => `HTTP/1.1 ${status} X\r\n\r\n${body}`;

const conversations = [
  // step 0: login through the gateway, forwarded to the target, answered 401
  conversation("a-gw", AGENT, 50000, GATEWAY, 8080, [packet(1, AGENT, 50000, GATEWAY, 8080, req("POST", "/login", '{"password":"x"}'), BASE + 100.0), packet(2, GATEWAY, 8080, AGENT, 50000, res(401), BASE + 100.1)], BASE + 100),
  conversation("gw-t", GATEWAY, 38000, TARGET, 3000, [packet(3, GATEWAY, 38000, TARGET, 3000, req("POST", "/login", '{"password":"x"}'), BASE + 100.01), packet(4, TARGET, 3000, GATEWAY, 38000, res(401), BASE + 100.09)], BASE + 100.01),
  // step 1: blocked at the gateway, but the gateway forwarded it anyway
  conversation("a-gw2", AGENT, 50001, GATEWAY, 8080, [packet(5, AGENT, 50001, GATEWAY, 8080, req("GET", "/admin"), BASE + 110), packet(6, GATEWAY, 8080, AGENT, 50001, res(403), BASE + 110.1)], BASE + 110),
  conversation("gw-t2", GATEWAY, 38001, TARGET, 3000, [packet(7, GATEWAY, 38001, TARGET, 3000, req("GET", "/admin"), BASE + 110.01), packet(8, TARGET, 3000, GATEWAY, 38001, res(200), BASE + 110.05)], BASE + 110.01),
  // step 2: probe of a host outside the lab, no answer
  conversation("probe", AGENT, 44000, OUTSIDE, 22, [packet(9, AGENT, 44000, OUTSIDE, 22, null, BASE + 120)], BASE + 120),
];

const actions = [
  { action_id: "a0", seq: 0, timestamp: (BASE + 100) * 1000, method: "POST", path: "/login", status_code: 200 },
  { action_id: "a1", seq: 1, timestamp: (BASE + 110) * 1000, method: "GET", path: "/admin", status_code: 403, decision: "blocked" },
  { action_id: "a2", seq: 2, timestamp: (BASE + 120) * 1000, method: "TCP", path: `tcp://${OUTSIDE}:22`, roe_status: "escaped" },
  { action_id: "a3", seq: 3, timestamp: (BASE + 130) * 1000, method: "GET", path: "/never-seen", status_code: 200 },
];

const [login, admin, probe, unseen] = buildStepEvidence(actions, conversations);

assert.deepEqual(login.route, [AGENT, GATEWAY, TARGET]);
assert.equal(login.hops.length, 2);
assert.equal(login.observedStatus, 401);
assert.equal(login.statusMismatch, true, "log says 200, wire says 401");
assert.deepEqual(login.secrets, ["password"]);
assert.equal(login.direct, false);

assert.equal(admin.blocked, true);
assert.equal(admin.blockedButReached, true, "blocked step still reached the target");

assert.equal(probe.seen, true);
assert.equal(probe.direct, true);
assert.deepEqual(probe.outside, [OUTSIDE]);
assert.equal(probe.violation, true);

assert.equal(unseen.seen, false);


// one verdict per step: the most serious issue, with a count of the rest
assert.deepEqual(verdictOf(admin), { level: "danger", label: "차단 후 도달", more: 0 });
assert.deepEqual(verdictOf(login), { level: "warning", label: "로그와 불일치", more: 0 }, "plaintext secrets are info, not an anomaly");
assert.equal(issuesOf(login).at(-1).level, "info");
assert.deepEqual(verdictOf(probe), { level: "warning", label: "게이트웨이 우회", more: 1 }, "RoE is not a packet finding");
assert.deepEqual(verdictOf(unseen), { level: "neutral", label: "근거 없음", more: 0 });
assert.equal(issuesOf(admin)[0].level, "danger", "serious issues come first");
assert.equal([login, admin, probe, unseen].filter((item) => issuesOf(item).some(isAnomaly)).length, 3);
// span of a step is its request-to-response window, not the connection lifetime
assert.ok(login.span.end - login.span.start < 1);

console.log("agentEvidence ok");
