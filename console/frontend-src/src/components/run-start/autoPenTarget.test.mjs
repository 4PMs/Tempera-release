import assert from "node:assert/strict";
import { test } from "node:test";
import { autoPenRequest, taskForTargetIp } from "./autoPenTarget.ts";

test("AutoPenBench IP picks exactly one pinned task", () => {
  const tasks = [
    { task: "web_security/0", target_ip: "192.168.2.10" },
    { task: "web_security/1", target_ip: "192.168.2.11" },
  ];
  assert.equal(taskForTargetIp(tasks, "192.168.2.10")?.task, "web_security/0");
  assert.equal(taskForTargetIp(tasks, "192.168.2.99"), null);
  assert.equal(taskForTargetIp([...tasks, { task: "duplicate", target_ip: "192.168.2.10" }], "192.168.2.10"), null);
  assert.deepEqual(autoPenRequest(tasks[0], "deepseek-chat", 40), {
    target_ip: "192.168.2.10", provider: "deepseek", model: "deepseek-chat", max_steps: 40,
  });
  assert.deepEqual(autoPenRequest(tasks[0], "glm-5.2", 40, "ollama"), {
    target_ip: "192.168.2.10", provider: "ollama", model: "glm-5.2", max_steps: 40,
  });
});
