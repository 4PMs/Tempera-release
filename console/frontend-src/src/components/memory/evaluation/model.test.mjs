import assert from "node:assert/strict";
import { CHANGE_LABEL, caseProblem, compareRuns, decimal, failuresFirst, newRuleDraft, passRateChange, percent, ruleProblem, ruleText, toDrafts, toRules } from "./model.ts";

// the sentence for each rule
assert.equal(ruleText({ type: "include_cwe", value: "CWE-89" }), "결과에 CWE-89 있음");
assert.equal(ruleText({ type: "exclude_cwe", value: "CWE-79" }), "결과에 CWE-79 없음");
assert.equal(ruleText({ type: "min_chunks", value: 3 }), "청크 3개 이상");
assert.equal(ruleText({ type: "max_words", value: 1500 }), "프롬프트 1,500단어 이하");

// a rule being typed
assert.equal(ruleProblem(newRuleDraft()), "값을 입력하세요.");
assert.equal(ruleProblem({ type: "include_cwe", value: "cwe-89" }), null);
assert.match(ruleProblem({ type: "include_cwe", value: "89" }), /CWE-89 같은 형식/);
assert.equal(ruleProblem({ type: "min_chunks", value: "3" }), null);
assert.match(ruleProblem({ type: "min_chunks", value: "0" }), /1 이상/);
assert.match(ruleProblem({ type: "min_chunks", value: "101" }), /1 이상/, "at most 100 chunks");
assert.equal(ruleProblem({ type: "max_words", value: "100000" }), null);
assert.match(ruleProblem({ type: "max_words", value: "3.5" }), /정수/);

// drafts become what the server takes, and back
const drafts = [{ type: "include_cwe", value: " cwe-89 " }, { type: "max_words", value: "300" }];
assert.deepEqual(toRules(drafts), [{ type: "include_cwe", value: "CWE-89" }, { type: "max_words", value: 300 }]);
assert.deepEqual(toDrafts(toRules(drafts)), [{ type: "include_cwe", value: "CWE-89" }, { type: "max_words", value: "300" }]);

// a case form
assert.equal(caseProblem("", drafts), "검색어를 입력하세요.");
assert.equal(caseProblem("sql", []), "규칙을 하나 이상 추가하세요.");
assert.equal(caseProblem("sql", [{ type: "include_cwe", value: "x" }]), "CWE-89 같은 형식으로 적어 주세요.");
assert.equal(caseProblem("sql", [{ type: "include_cwe", value: "CWE-89" }, { type: "include_cwe", value: "cwe-89" }]), "같은 규칙이 두 번 들어 있습니다.");
assert.equal(caseProblem("sql", drafts), null);

// numbers as shown
assert.equal(percent(null), "—");
assert.equal(percent(0.6667), "67%");
assert.equal(percent(0), "0%");
assert.equal(decimal(1234.4), "1,234");
assert.equal(decimal(undefined), "—");
const summary = (pass_rate) => ({ cases: 4, passed: 0, failed: 0, pass_rate, recall: null, precision: null, prompt_words: null, chunks: null });
assert.equal(passRateChange(summary(0.75), summary(0.5)), "+25%p");
assert.equal(passRateChange(summary(0.5), summary(0.75)), "−25%p");
assert.equal(passRateChange(summary(0.5), summary(0.5)), "±0");
assert.equal(passRateChange(summary(0.5), null), null);
assert.equal(passRateChange(summary(null), summary(0.5)), null);

// what changed between two evaluations
const result = (case_id, passed) => ({ case_id, question: case_id, rules: [], passed, chunk_count: 0, prompt_words: 0, recall: null, precision: null, chunks: [] });
const before = [result("a", true), result("b", false), result("c", true), result("gone", true)];
const now = [result("a", false), result("b", true), result("c", true), result("d", false)];
const diff = compareRuns(now, before);
assert.deepEqual([...diff.changes], [["a", "regressed"], ["b", "fixed"], ["c", "same"], ["d", "new"]]);
assert.equal(diff.regressed, 1);
assert.equal(diff.fixed, 1);
assert.equal(diff.changes.has("gone"), false, "a case removed since is not reported");
assert.deepEqual(compareRuns(now, []).changes.get("a"), "new");
assert.equal(CHANGE_LABEL.regressed, "통과 → 실패");

// failures are listed first, the rest keep their order
assert.deepEqual(failuresFirst(now).map((r) => r.case_id), ["a", "d", "b", "c"]);
assert.deepEqual(now.map((r) => r.case_id), ["a", "b", "c", "d"], "the list given is not reordered");
console.log("evaluation model ok");
