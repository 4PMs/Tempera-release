import assert from "node:assert/strict";
import { claimText, limits, reasonText, word, STATE } from "./verificationModel.ts";

const same = (text, values) => Object.entries(values ?? {}).reduce((s, [k, v]) => s.replace(`{${k}}`, v), text);
assert.equal(word(STATE, "refuted", same), "반박됨");
assert.equal(word(STATE, "new_state", same), "new state", "a value the table does not know keeps its own text");
assert.equal(word(STATE, null, same), "—");
assert.equal(reasonText("finding has no ClaimSpec", same), "Finding에 검증할 주장(ClaimSpec)이 없습니다.");
assert.equal(reasonText("evidence abcdefghijklmnop could not be read: gone", same), "증적 abcdefghijkl…을 읽을 수 없습니다: gone");
assert.equal(reasonText("a model's own note", same), "a model's own note");
assert.deepEqual(limits(null, same), ["검증 결과가 없어 어떤 것도 확인되지 않았습니다."]);
assert.equal(limits({ evidence_provenance: "independent_confirmed", exploitability: "confirmed", observed_test_impact: "observed", impact: "confirmed", reachability: "observed" }, same).length, 0, "a fully established verdict names no limit");
assert.equal(limits({ evidence_provenance: "agent_only", impact: "none" }, same).length, 4);
assert.equal(claimText({ a: 1, b: { c: 2 } }), 'a: 1, b: {"c":2}');
console.log("verification model tests passed");
