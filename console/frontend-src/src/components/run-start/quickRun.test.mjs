import assert from "node:assert/strict";
import { draftRequest, quickContext } from "./quickRunModel.ts";

const providers = [{ id: 1, provider: "openai", model: "gpt-a", has_key: false }, { id: 2, provider: "anthropic", model: "claude-b", has_key: true }, { id: 3, provider: "deepseek", model: "ds-c", has_key: true }];
const envs = [{ name: "shop", base_url: "http://shop" }, { name: "pay", base_url: "http://pay" }];

assert.deepEqual(quickContext(providers, { model: "ds-c", has_key: true }, envs, "pay"), { model: { model: "ds-c", provider: "deepseek" }, environment: envs[1] }, "the active model when its key is set, the environment the form last used");
assert.equal(quickContext(providers, { model: "gpt-a", has_key: false }, envs, "").model.model, "claude-b", "an active model without a key gives way to the first one that has one");
assert.equal(quickContext(providers, {}, envs, "gone").environment.name, "shop", "an environment that no longer exists gives way to the first");
assert.equal(quickContext(providers.map((p) => ({ ...p, has_key: false })), {}, envs, "").model, null, "no model with a key, none is guessed");
assert.equal(quickContext(providers, {}, [], "").environment, null);

const body = draftRequest({ model: "m", provider: "p" }, envs[0]);
assert.equal(body.environment, "shop");
assert.equal(body.target_url, "http://shop");
assert.equal(body.autonomous_unbounded, true);
assert.equal("max_steps" in body || "timeout" in body, false, "no caps");
console.log("quick run tests passed");
