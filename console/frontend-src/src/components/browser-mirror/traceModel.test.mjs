import assert from "node:assert/strict";
import { actionAt, buildTrace, clock, requestsDuring } from "./traceModel.ts";

const at = (seconds) => new Date(Date.UTC(2026, 9, 6, 14, 0, seconds)).toISOString();
const events = [
  { seq: 0, timestamp: at(10), action: "goto", op: "goto", url: "http://t/" },
  { seq: 1, timestamp: at(14), action: "click", op: "click", target: "#q", action_box: { x: 1, y: 2, width: 3, height: 4 }, viewport_size: { width: 1280, height: 720 } },
  { seq: 2, timestamp: at(15), action: "submit", op: "submit", ok: false, error: "timeout" },
  { seq: 2, timestamp: at(19), action: "goto", op: "goto", canary_triggered: true },
  { seq: 3, timestamp: at(30), action: "episode_end", video: "page.webm" },
];
const album = [
  { index: 1, file: "a.png", seq: 0 }, { index: 2, file: "b.png", seq: 1 },
  { index: 3, file: "c1.png", seq: 2 }, { index: 4, file: "c2.png", seq: 2 },
];
const requests = [
  { seq: 0, timestamp: at(9), method: "GET", path: "/early" },
  { seq: 1, timestamp: at(16), method: "GET", path: "/mid", status_code: 200, decision: "allowed" },
  { seq: 2, timestamp: at(25), method: "POST", path: "/late" },
  { seq: 3, timestamp: null, method: "GET", path: "/untimed" },
];
const model = buildTrace(events, album, [{ action: 2, before: "b0.png", after: "b1.png" }], requests);

// The first action is time zero; each ends where the next begins and the last where the episode ended.
assert.deepEqual(model.actions.map((action) => [action.start, action.end]), [[0, 4], [4, 5], [5, 9], [9, 20]]);
assert.equal(model.span, 20);
assert.equal(model.video, "page.webm");
assert.equal(model.ended, true);
assert.deepEqual(model.viewport, { width: 1280, height: 720 });

// Two actions sharing a seq take the pictures of that seq in order; an action without a picture has none.
assert.deepEqual(model.actions.map((action) => action.capture), ["a.png", "b.png", "c1.png", "c2.png"]);
assert.equal(model.actions[1].before, "b0.png");
assert.equal(model.actions[0].before, undefined);
assert.deepEqual([model.actions[2].ok, model.actions[2].error, model.actions[3].canary], [false, "timeout", true]);

// Requests without a time cannot be placed on the axis and are left out; ones before the first action are kept with a negative start.
assert.deepEqual(model.requests.map((request) => [request.path, request.start]), [["/early", -1], ["/mid", 6], ["/late", 15]]);
assert.deepEqual(requestsDuring(model, model.actions[2]).map((request) => request.path), ["/mid"]);
assert.deepEqual(requestsDuring(model, model.actions[3]).map((request) => request.path), ["/late"]);
assert.deepEqual(requestsDuring(model, undefined, { start: 0, end: 10 }).map((request) => request.path), ["/mid"]);

// A Run still going has no recording and no end time.
const live = buildTrace(events.slice(0, 2), album, [], []);
assert.deepEqual([live.ended, live.video, live.span], [false, "", 4]);
assert.deepEqual(buildTrace([], [], [], []).actions, []);

// A missing timestamp keeps the previous action's time instead of inventing one.
assert.deepEqual(buildTrace([{ seq: 0, timestamp: at(1), op: "goto" }, { seq: 1, op: "click" }], [], [], []).actions.map((action) => action.start), [0, 0]);

assert.deepEqual([0, 1, 2, 3, 4].map((index) => actionAt(model.actions, [0, 4, 5, 9, 12][index])), [0, 1, 2, 3, 3]);
assert.equal(actionAt(model.actions, -3), 0);
assert.deepEqual([0.5, 1.24, 65].map(clock), ["500ms", "1.2s", "1:05"]);
