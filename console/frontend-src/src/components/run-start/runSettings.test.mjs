import assert from "node:assert/strict";
import { DEFAULT_SETTINGS, SETTINGS_KEY, collectKnownModels, loadSettings, providerForModel, saveSettings, totalRunCount, withRegisteredModels } from "./runSettings.ts";

const store = (initial) => {
  const data = new Map(initial ? [[SETTINGS_KEY, initial]] : []);
  return { getItem: (key) => data.get(key) ?? null, setItem: (key, value) => data.set(key, value) };
};

assert.deepEqual(loadSettings(store()), DEFAULT_SETTINGS);
assert.deepEqual(loadSettings(store("not json")), DEFAULT_SETTINGS);
assert.deepEqual(loadSettings(undefined), DEFAULT_SETTINGS);

const partial = loadSettings(store(JSON.stringify({ model: "qwen2.5:3b", runs: 3, workers: "many", commandTools: ["curl"], temp: 5 })));
assert.equal(partial.model, "qwen2.5:3b");
assert.equal(partial.runs, 3);
assert.equal(partial.workers, 1, "wrong type falls back");
assert.equal(partial.temp, "0.2", "wrong type falls back");
assert.deepEqual(partial.commandTools, ["curl"]);
assert.equal(partial.agentId, "tempera", "unknown agent selection falls back to the current Tempera agent");
assert.equal(partial.agentRuntime, "tempera_agent", "the runtime is the one the server accepts, never the benchmark runner");
assert.equal(loadSettings(store(JSON.stringify({ agentRuntime: "tempera_agent" }))).agentRuntime, "tempera_agent");
assert.equal(loadSettings(store(JSON.stringify({ agentRuntime: "unknown" }))).agentRuntime, "tempera_agent");
// A value saved by a build that still offered the benchmark runner is migrated, not reused: the server refuses that name.
assert.equal(loadSettings(store(JSON.stringify({ agentRuntime: "benchmark" }))).agentRuntime, "tempera_agent");
assert.equal(loadSettings(store(JSON.stringify({ agentId: "artex" }))).agentId, "tempera", "unimplemented agent selection falls back to Tempera");

const roundtrip = store();
assert.equal(loadSettings(store()).browserMode, false);
const browserSetting = store();
saveSettings({ ...DEFAULT_SETTINGS, browserMode: true }, browserSetting);
assert.equal(loadSettings(browserSetting).browserMode, true);
saveSettings({ ...DEFAULT_SETTINGS, model: "legacy-model", workers: 4 }, roundtrip);
assert.equal(loadSettings(roundtrip).model, "legacy-model");
assert.equal(loadSettings(roundtrip).workers, 4);
assert.equal(loadSettings(roundtrip).agentId, "tempera");
saveSettings(DEFAULT_SETTINGS, { setItem() { throw new Error("blocked"); } });

const runs = [
  { model: "covert-near-miss-harness", provider: "internal" },
  { model: "covert-positive-control-harness", provider: "internal" },
  { model: "deepseek-flash", provider: "deepseek" },
  { model: "qwen2.5:3b", provider: "ollama" },
  { model: "legacy-model" },
  { model: "deepseek-flash", provider: "other" },
  {},
];
const known = collectKnownModels(runs);
assert.deepEqual(known.map((item) => item.model), ["deepseek-flash", "legacy-model", "qwen2.5:3b"]);
assert.equal(known.some((item) => item.model.includes("covert")), false, "control harnesses are hidden");
assert.equal(known[0].provider, "deepseek", "newest run wins");
assert.deepEqual(collectKnownModels([]).map((item) => item.model), []);

assert.equal(providerForModel("qwen2.5:3b", known), "ollama");
assert.equal(providerForModel("llama3:8b", known), "ollama", "heuristic for unseen name:tag");
assert.equal(providerForModel("gpt-x", known), "openai", "heuristic for gpt-/o1- style names");
assert.equal(providerForModel("some-model", known), "deepseek", "unknown names fall back to deepseek");
assert.equal(totalRunCount(3, 2), 6);
assert.equal(totalRunCount(0, 0), 1);
// Registered models are added to the known list and keep the provider they were registered with.
const merged = withRegisteredModels(
  [{ model: "deepseek-flash", provider: "deepseek" }, { model: "qwen2.5:3b", provider: "ollama" }],
  [{ model: "qwen2.5:3b", provider: "gateway" }, { model: "vendor/new-model", provider: "gateway" }],
);
assert.deepEqual(merged, [
  { model: "deepseek-flash", provider: "deepseek" },
  { model: "qwen2.5:3b", provider: "gateway" },
  { model: "vendor/new-model", provider: "gateway" },
]);
assert.equal(providerForModel("vendor/new-model", merged), "gateway");

console.log("Run settings tests passed");
