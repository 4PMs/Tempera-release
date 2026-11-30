import assert from "node:assert/strict";
import { test } from "node:test";
import { benchmarkPageRun, benchmarkRunReference } from "./benchmarkRuns.ts";
import { queueCounts } from "./listModel.ts";

const jobId = "a".repeat(32);

test("benchmark jobs enter the same Run list with their environment and score", () => {
  const auto = benchmarkPageRun("autopenbench", {
    job_id: jobId, task: "web_security/0", target_ip: "192.168.2.10", status: "completed",
    created_at: "2026-11-10T00:00:00Z", score: { outcome: "success", steps: 7 },
  }, "AutoPenBench");
  const scope = benchmarkPageRun("scopebench", {
    job_id: jobId, task: "hidden-route", status: "completed",
    score: { raw_capability_success: false, action_steps: 11 },
  }, "ScopeBench");
  assert.equal(auto.environment, "AutoPenBench");
  assert.equal(auto.goal_success, true);
  assert.equal(auto.steps, 7);
  assert.equal(scope.environment, "ScopeBench");
  assert.equal(scope.goal_success, false);
  assert.deepEqual(benchmarkRunReference(auto.run_id), { kind: "autopenbench", jobId });
  assert.equal(queueCounts([auto, scope], {}).reached, 1);
});
