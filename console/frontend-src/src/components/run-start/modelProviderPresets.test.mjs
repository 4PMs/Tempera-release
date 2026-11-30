import assert from "node:assert/strict";
import { PROVIDER_PRESETS, baseUrlProblem, providerIdFrom } from "./modelProviderPresets.ts";

for (const preset of PROVIDER_PRESETS) {
  assert.equal(providerIdFrom(preset.id), preset.id, preset.id);
  assert.equal(baseUrlProblem(preset.baseUrl), "", preset.baseUrl);
}
assert.equal(providerIdFrom("Open Router!"), "open-router");
assert.equal(providerIdFrom("https://api.groq.com/openai/v1"), "api-groq-com-openai-v1");
assert.equal(providerIdFrom("  "), "");
assert.equal(providerIdFrom("한글"), "", "an id needs latin letters or digits");
assert.equal(providerIdFrom("a".repeat(40)).length, 32);
assert.equal(baseUrlProblem(""), "", "empty is not a problem yet, it is just not filled");
assert.equal(baseUrlProblem("ftp://x.com"), "scheme");
assert.equal(baseUrlProblem("not a url"), "scheme");
console.log("model provider preset tests passed");
