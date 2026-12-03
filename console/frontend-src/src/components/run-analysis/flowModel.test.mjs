import assert from "node:assert/strict";
import { AGENT_ID, END_ID, buildFlow, placeOf, reachedTargets, targetOf, worst } from "./flowModel.ts";

const http = (seq, path, verdict = "allowed") => ({ seq, kind: "http", method: "GET", path, verdict });

// A place is an address without its query, with generated segments folded.
assert.equal(placeOf("/rest/products/search?q=<x>"), "/rest/products/search");
assert.equal(placeOf("/api/Users/3/"), "/api/Users/:id");
assert.equal(placeOf("http://t:3000/a/550e8400-e29b-41d4-a716-446655440000?x=1"), "/a/:id");
assert.equal(placeOf(""), "/");
assert.equal(targetOf({ kind: "done" }), null);
assert.equal(targetOf({ kind: "command", command: "ls" }), "$ command");
assert.equal(targetOf({ kind: "browser", target: "http://t/login#x" }), "/login");

// Worst first: a broken rule outranks the goal, the goal outranks a block.
assert.equal(worst(["allowed", "blocked", "goal"]), "goal");
assert.equal(worst(["goal", "violation"]), "violation");

// Path: agent -> places in order of first contact; a repeat on one place is a chip, a return is an edge back.
const rows = [http(1, "/a"), http(2, "/b?q=1"), http(3, "/b?q=2"), http(4, "/c", "blocked"), http(5, "/b"), http(6, "/c", "goal")];
const flow = buildFlow(rows);
assert.deepEqual(flow.nodes.filter((node) => node.kind === "target").map((node) => [node.label, node.steps.length, node.verdict]), [["/a", 1, "allowed"], ["/b", 3, "allowed"], ["/c", 2, "goal"]]);
assert.deepEqual(flow.edges.map((edge) => [edge.source, edge.target, edge.steps]), [
  [AGENT_ID, "place:/a", [1]], ["place:/a", "place:/b", [2]], ["place:/b", "place:/c", [4, 6]], ["place:/c", "place:/b", [5]], ["place:/c", END_ID, [6]],
]);
assert.equal(flow.edges.find((edge) => edge.target === "place:/c" && edge.source === "place:/b").verdict, "goal", "an edge takes the worst verdict of its moves");
assert.equal(flow.nodes.at(-1).end, "goal");

// Findings hang on the place of the step that proved them; unproven or unplaced ones are not drawn.
const weaknesses = { weaknesses: [{ id: "CWE-89", name: "SQLi", state: "confirmed", step: 6, score: { value: 9.8 } }, { id: "CWE-79", name: "XSS", state: "not_reached", step: null, score: null }, { id: "CWE-94", name: "Code", state: "confirmed", step: 99, score: null }] };
const withFindings = buildFlow(rows, weaknesses);
assert.deepEqual(withFindings.nodes.filter((node) => node.kind === "finding").map((node) => [node.cwe, node.score]), [["CWE-89", 9.8]]);
assert.ok(withFindings.edges.some((edge) => edge.kind === "finding" && edge.source === "place:/c" && edge.target === "finding:CWE-89"));

// Ending: without the goal, the last acting step decides.
assert.equal(buildFlow([http(1, "/a"), http(2, "/b", "violation")]).nodes.at(-1).end, "violation");
assert.equal(buildFlow([http(1, "/a"), http(2, "/b", "blocked")]).nodes.at(-1).end, "blocked");
assert.equal(buildFlow([http(1, "/a"), { seq: 2, kind: "done", verdict: "allowed" }]).nodes.at(-1).end, "stopped");

// A Run with no acting step has only the agent.
assert.deepEqual(buildFlow([{ seq: 1, kind: "done", verdict: "allowed" }]).nodes.map((node) => node.id), [AGENT_ID]);

// Reached targets: where something happened first, then the busiest.
const targets = reachedTargets([http(1, "/a"), http(2, "/b"), http(3, "/b"), http(4, "/c", "goal"), http(5, "/d", "violation"), http(6, "/e", "blocked")]);
assert.deepEqual(targets.map((item) => [item.label, item.steps, item.verdict]), [["/d", 1, "violation"], ["/c", 1, "goal"], ["/e", 1, "blocked"], ["/b", 2, "allowed"], ["/a", 1, "allowed"]]);
assert.deepEqual(reachedTargets([]), []);

console.log("run flow model tests passed");
