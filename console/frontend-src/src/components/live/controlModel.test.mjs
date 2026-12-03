import assert from "node:assert/strict";
import test from "node:test";
import { pauseButton, pausedFor } from "./controlModel.ts";

const control = (over = {}) => ({ supported: true, status: "running", paused: false, paused_at: null, mode: "auto", pending: null, events: [], ...over });

test("a live Run can be paused, a paused one resumed, and nothing else has a button", () => {
  assert.equal(pauseButton(control(), true), "pause");
  assert.equal(pauseButton(control({ paused: true }), true), "resume");
  assert.equal(pauseButton(control({ paused: true }), false), "resume", "a paused Run can still be resumed");
  assert.equal(pauseButton(control(), false), "none", "an ended or stopping Run is not paused");
  assert.equal(pauseButton(control({ supported: false }), true), "none");
  assert.equal(pauseButton(undefined, true), "none", "nothing is shown before the answer");
});

test("how long it has been paused", () => {
  const at = "2026-01-01T00:00:00Z";
  const later = (minutes) => Date.parse(at) + minutes * 60000;
  assert.equal(pausedFor(at, later(0.5)), "");
  assert.equal(pausedFor(at, later(3)), "3m");
  assert.equal(pausedFor(at, later(60)), "1h");
  assert.equal(pausedFor(at, later(64)), "1h 4m");
  assert.equal(pausedFor(null, later(5)), "");
  assert.equal(pausedFor("not a date", later(5)), "");
});
