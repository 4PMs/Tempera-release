import assert from "node:assert/strict";
import { agentsOf } from "./runAgents.ts";

assert.deepEqual(agentsOf([]), { ids: [], latest: null });
const events = [{ role: "planner" }, { agent_group: "report-writer" }, { worker_role: "penetration-testing" }, { agent_group: "report-writer" }, {}];
const { ids, latest } = agentsOf(events);
assert.deepEqual(ids, ["auto", "penetration-testing", "report-writer", "planner"], "known agents first in the product's order, unknown ones after");
assert.equal(latest, "auto", "an event naming no agent belongs to Auto, and the last event decides which agent is marked");
assert.equal(agentsOf([{ agent_group: "report-writer" }]).latest, "report-writer");
console.log("run agents tests passed");
