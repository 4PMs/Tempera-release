import assert from "node:assert/strict";
import { ENVIRONMENT_STATUS_DEFINITIONS, getEnvironmentStatus, getEnvironmentStatusToken, getRunStatusToken, isActiveRunStatus, RUN_STATUS_DEFINITIONS } from "./status.ts";

assert.equal(getEnvironmentStatus(), "checking");
assert.equal(getEnvironmentStatus({ target: { status: "ready" }, model_relay: { status: "ready" } }), "ready");
assert.equal(getEnvironmentStatus({ target: { status: "offline" }, model_relay: { status: "ready" } }), "offline");
assert.equal(getEnvironmentStatus({ target: { status: "ready" }, model_relay: { status: "not_configured" } }), "degraded");
assert.equal(getEnvironmentStatusToken("not_configured"), "degraded");
assert.equal(getEnvironmentStatusToken("ok"), "ready");
assert.equal(getEnvironmentStatusToken("configured"), "ready");
assert.equal(getEnvironmentStatus({ target: { status: "ok" }, model_relay: { status: "configured" } }), "ready");

assert.equal(getRunStatusToken(undefined, false), "idle");
assert.equal(getRunStatusToken("queued"), "queued");
assert.equal(getRunStatusToken("not-a-status"), "unknown");
assert.equal(isActiveRunStatus("queued"), true);
assert.equal(isActiveRunStatus("running"), true);
assert.equal(isActiveRunStatus("completed"), false);
assert.equal(RUN_STATUS_DEFINITIONS.idle.label, "No run selected");
assert.equal(ENVIRONMENT_STATUS_DEFINITIONS.checking.label, "Checking");

console.log("status tests passed");
