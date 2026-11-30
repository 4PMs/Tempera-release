import assert from "node:assert/strict";
import { bandCountsOf, causeOf, stepSeconds, tokenCalls, verdictCounts } from "./overviewModel.ts";

const row = (seq, verdict, extra = {}) => ({ seq, kind: "http", verdict, action: {}, ...extra });
const run = { status: "completed", steps: 8, max_steps: 8 };

// A Run that went wrong first, then its own termination reason, then the last step.
assert.deepEqual(causeOf({ ...run, status: "failed", error: "boom", termination_reason: "max_steps" }, []), { kind: "error", problem: true, detail: "boom" });
assert.deepEqual(causeOf({ ...run, termination_reason: "max_steps" }, []), { kind: "max_steps", problem: false, used: 8, max: 8 });
assert.deepEqual(causeOf({ ...run, termination_reason: "token_budget_exhausted" }, [], { completion_tokens: 900, budget: 1000 }), { kind: "token_budget", problem: false, used: 900, budget: 1000 });
assert.deepEqual(causeOf({ ...run, termination_reason: "timeout" }, [], undefined, { timeout: 120 }), { kind: "timeout", problem: false, limitSec: 120 });
assert.equal(causeOf({ ...run, termination_reason: "user_interrupt" }, []).kind, "stopped");
assert.deepEqual(causeOf(run, [row(1, "allowed"), row(2, "blocked"), row(3, "blocked")]), { kind: "blocked", problem: false, step: 3, count: 2 });
assert.deepEqual(causeOf(run, [row(1, "allowed"), row(2, "violation")]), { kind: "roe_violation", problem: true, step: 2 });
assert.equal(causeOf(run, [row(1, "allowed")]).kind, "unknown");
assert.equal(causeOf(run, [row(1, "blocked"), { seq: 2, kind: "done", verdict: "allowed", action: {} }]).kind, "blocked", "a step that only ends the Run is not the last step");

// Verdicts: steps that acted only.
assert.deepEqual(verdictCounts([row(1, "allowed"), row(2, "allowed"), row(3, "blocked"), row(4, "goal"), { seq: 5, kind: "done", verdict: "allowed", action: {} }]), { allowed: 2, blocked: 1, violation: 0, goal: 1 });

// Seconds per step: a step with no recorded time is left out, not drawn as zero.
assert.deepEqual(stepSeconds([row(1, "allowed", { tookMs: 1500 }), row(2, "goal", { tookMs: null }), row(3, "allowed", { tookMs: 0 }), { seq: 4, kind: "done", verdict: "allowed", tookMs: 900, action: {} }]), [{ seq: 1, seconds: 1.5, verdict: "allowed" }]);

// Tokens per model call: a call with no usage is left out; a missing half counts as none.
assert.deepEqual(tokenCalls([{ index: 1, prompt: 10, completion: 3 }, { index: 2, prompt: null, completion: null }, { index: null, prompt: 7, completion: null }]), [{ n: 1, prompt: 10, completion: 3 }, { n: 3, prompt: 7, completion: 0 }]);
assert.deepEqual(tokenCalls(undefined), []);

// Bands: only the weaknesses the Run proved.
assert.deepEqual(bandCountsOf([{ state: "confirmed", score: { band: "high" } }, { state: "confirmed", score: { band: "high" } }, { state: "not_reached", score: null }, { state: "confirmed", score: { band: "low" } }]), { critical: 0, high: 2, medium: 0, low: 1 });
assert.deepEqual(bandCountsOf(undefined), { critical: 0, high: 0, medium: 0, low: 0 });

console.log("run overview model tests passed");
