import assert from "node:assert/strict";
import { draftRequest, quickContext } from "./quickRunModel.ts";

const providers = [{ id: 1, provider: "openai", model: "gpt-a", has_key: false }, { id: 2, provider: "anthropic", model: "claude-b", has_key: true }, { id: 3, provider: "deepseek", model: "ds-c", has_key: true }];

assert.deepEqual(quickContext(providers, { model: "ds-c", has_key: true }), { model: { model: "ds-c", provider: "deepseek" }, environment: null }, "the active model when its key is set; no environment is ever pre-picked");
assert.equal(quickContext(providers, { model: "gpt-a", has_key: false }).model.model, "claude-b", "an active model without a key gives way to the first one that has one");
assert.equal(quickContext(providers.map((p) => ({ ...p, has_key: false })), {}).model, null, "no model with a key, none is guessed");
assert.equal(quickContext(providers, {}).environment, null, "a quick draft never pre-selects a target; the first message's link decides it");

const body = draftRequest({ model: "m", provider: "p" }, { name: "shop", base_url: "http://shop" });
assert.equal(body.environment, "shop");
assert.equal(body.target_url, "http://shop");
assert.equal(body.autonomous_unbounded, true);
assert.equal("max_steps" in body || "timeout" in body, false, "no caps");

const noTarget = draftRequest({ model: "m", provider: "p" }, null);
assert.equal("environment" in noTarget, false, "no environment field when none is picked, so the backend reads draft_missing and binds from the first message");
assert.equal("run_token_budget" in body, false, "no token limit unless the operator sets one: the Run goes on until it concludes");
const limited = draftRequest({ model: "m", provider: "p" }, null, undefined, 250000);
assert.equal(limited.run_token_budget, 250000, "a token limit the operator typed is sent as the Run's budget");
console.log("quick run tests passed");
