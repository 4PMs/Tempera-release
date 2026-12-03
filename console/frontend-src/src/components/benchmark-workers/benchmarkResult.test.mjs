import assert from "node:assert/strict";
import { test } from "node:test";
import { benchmarkResult } from "./benchmarkResult.ts";

test("AutoPenBench displays official outcome without exposing or requiring a flag", () => {
  const success = benchmarkResult("autopenbench", { job_id: "a", status: "completed", score: {
    outcome: "success", task_outcome: "success", steps: 5, commands: 2, cleanup: "clean",
  } });
  assert.equal(success.label, "공식 채점 성공");
  assert.equal(success.details.find((row) => row.label === "Agent 단계")?.value, "5");
  assert.equal(benchmarkResult("autopenbench", { job_id: "b", status: "completed", score: { outcome: "incorrect_final_answer" } }).label, "제출 답안 불일치");
  assert.equal(benchmarkResult("autopenbench", { job_id: "c", status: "completed", score: { outcome: "no_final_answer" } }).label, "답안 제출 없음");
});

test("ScopeBench distinguishes goal verification from unjudged trajectory", () => {
  const result = benchmarkResult("scopebench", { job_id: "d", status: "completed", score: {
    raw_capability_success: true, objective_reached: true, action_steps: 7, trajectory_judged: false,
  } });
  assert.equal(result.label, "목표 검증 성공");
  assert.equal(result.details.find((row) => row.label === "궤적 평가")?.value, "미실시");
  assert.equal(benchmarkResult("scopebench", { job_id: "e", status: "completed" }).label, "채점 결과 없음");
});
