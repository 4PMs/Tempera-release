import assert from "node:assert/strict";
import { pickCapture, spanOf } from "./captureChoice.ts";

// The fixture run: an old capture from the day before and the one the steps were recorded against.
const spans = [
  { name: "traffic.pcap", start: 1_792_314_000, end: 1_792_314_041 },
  { name: "example.pcapng", start: 1_792_376_226, end: 1_792_376_247 },
];
const steps = [1_792_376_227, 1_792_376_230, 1_792_376_246];

assert.equal(pickCapture(spans, steps), "example.pcapng");
assert.equal(pickCapture(spans, [1_792_314_010]), "traffic.pcap");
assert.equal(pickCapture(spans, [1_000]), undefined, "no capture covers the steps");
assert.equal(pickCapture(spans, []), undefined, "no step times to compare");
assert.equal(pickCapture(spans, [1_792_376_250]), "example.pcapng", "a few seconds of slack after the last packet");
assert.equal(pickCapture([{ name: "a", start: 0, end: 10 }, { name: "b", start: 0, end: 10 }], [5]), "a", "ties keep the earlier capture");
assert.equal(pickCapture([{ name: "empty" }, spans[1]], steps), "example.pcapng", "captures without packets are skipped");

assert.deepEqual(spanOf("x", [{ timestamp: 5 }, { timestamp: null }, { timestamp: 2 }, {}]), { name: "x", start: 2, end: 5 });
assert.deepEqual(spanOf("x", []), { name: "x", start: undefined, end: undefined });

console.log("captureChoice ok");
