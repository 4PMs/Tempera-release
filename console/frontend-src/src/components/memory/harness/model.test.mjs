import assert from "node:assert/strict";
import { BUILTIN_TEMPLATES, applyTemplate, applyVerb, isWhole, add, allProblems, canMove, cweText, inPipelineOrder, isRequired, move, newComponent, parseCwes, problems, remove, sameHarness, stageLine, summarize, update } from "./model.ts";

const base = [
  { id: "retrieval", type: "retrieval", name: "검색", enabled: true, params: { query: "", top_k: 10, min_score: 0 } },
  { id: "format", type: "format", name: "컨텍스트 형식", enabled: true, params: { template: "", max_chars: 4000 } },
];

// adding keeps the pipeline order: filters before the format, instruction blocks after it
let list = add(base, newComponent("instruction"));
list = add(list, newComponent("filter"));
list = add(list, newComponent("filter"));
assert.deepEqual(list.map((c) => c.type), ["retrieval", "filter", "filter", "format", "instruction"]);
assert.deepEqual(inPipelineOrder([...list].reverse()).map((c) => c.type), ["retrieval", "filter", "filter", "format", "instruction"]);
assert.equal(new Set(list.map((c) => c.id)).size, list.length, "new components get distinct ids");

// the two the pipeline needs cannot be removed; the rest can
assert.equal(isRequired(list[0]), true);
assert.equal(remove(list, "retrieval").length, list.length);
assert.equal(remove(list, "format").length, list.length);
assert.equal(remove(list, list[1].id).length, list.length - 1);

// moving stays inside a kind
const [, first, second] = list;
assert.deepEqual(move(list, first.id, 1).map((c) => c.id).slice(1, 3), [second.id, first.id]);
assert.equal(canMove(list, first.id, -1), false, "a filter cannot move above the retrieval");
assert.equal(canMove(list, second.id, 1), false, "or below the format");
assert.equal(move(list, "retrieval", 1), list, "no change returns the same list");

// editing one component leaves the others alone and merges params
const edited = update(list, "retrieval", { params: { top_k: 5 } });
assert.deepEqual(edited[0].params, { query: "", top_k: 5, min_score: 0 });
assert.equal(edited[1], list[1]);
assert.equal(sameHarness(list, edited), false);
assert.equal(sameHarness(list, structuredClone(list)), true);

// summaries
assert.equal(summarize(base[0]), "Top 10 · 유사도 제한 없음");
assert.equal(summarize(update(base, "retrieval", { params: { min_score: 0.35 } })[0]), "Top 10 · 유사도 35% 이상");
assert.equal(summarize({ ...first, params: { min_severity: "high", include_cwe: [], exclude_cwe: ["CWE-79"] } }), "높음 이상 · 제외 CWE-79");
assert.equal(summarize(base[1]), "기본 형식 · 최대 4,000자");
assert.match(summarize({ id: "i", type: "instruction", name: "x", enabled: true, params: { text: "Be  thorough\nand slow", position: "after" } }), /^컨텍스트 뒤 · Be thorough and slow$/);

// problems are reported in the form's words, and a fresh component is not one of them except where the reader must write something
assert.deepEqual(problems(base[0]), []);
assert.deepEqual(problems(first), []);
assert.deepEqual(problems(newComponent("instruction")), ["지시문 내용이 비어 있습니다."]);
assert.ok(problems({ ...first, params: { min_severity: "", include_cwe: [], exclude_cwe: [] } }).includes("필터에는 조건이 하나 이상 필요합니다."));
assert.match(problems({ ...first, params: { min_severity: "", include_cwe: ["89"], exclude_cwe: [] } })[0], /CWE-89 같은 형식/);
assert.deepEqual(problems(update(base, "retrieval", { params: { top_k: 0 } })[0]), ["Top K는 1~50 사이의 정수여야 합니다."]);
assert.deepEqual(problems(update(base, "format", { params: { template: "{title} {secret}" } })[1]), ["{secret}은(는) 쓸 수 없는 항목입니다."]);
assert.deepEqual(problems(update(base, "format", { params: { template: "{index}. {title} [{severity}]" } })[1]), []);
assert.equal(allProblems(list).length, 1, "only the empty instruction");
assert.equal(allProblems(list)[0].name, "지시문");

// CWE fields
assert.deepEqual(parseCwes("cwe-89, CWE-79  cwe-89"), ["CWE-89", "CWE-79"]);
assert.deepEqual(parseCwes(""), []);
assert.equal(cweText(["CWE-89", "CWE-79"]), "CWE-89, CWE-79");

// trace lines
assert.equal(stageLine({ kind: "retrieval", status: "succeeded", input: {}, output: { count: 7, below_min_score: 3 } }), "7개 검색 · 유사도 미달 3개 제외");
assert.equal(stageLine({ kind: "filter", status: "succeeded", input: { count: 7 }, output: { count: 5, removed: ["a", "b"] } }), "7 → 5개 · 제외 2");
assert.equal(stageLine({ kind: "format", status: "succeeded", input: {}, output: { words: 1234 } }), "1,234단어");
assert.equal(stageLine({ kind: "filter", status: "skipped", input: {}, output: {} }), "건너뜀 (꺼져 있음)");
// built-in templates: each whole one is a harness the server would accept; each piece is valid on its own
assert.ok(BUILTIN_TEMPLATES.length >= 8);
assert.equal(new Set(BUILTIN_TEMPLATES.map((t) => t.id)).size, BUILTIN_TEMPLATES.length);
for (const template of BUILTIN_TEMPLATES) {
  assert.deepEqual(allProblems(template.components), [], `${template.id} has no problems`);
  assert.ok(template.name && template.blurb && template.builtin);
  assert.deepEqual(template.components.map((c) => c.type), inPipelineOrder(template.components).map((c) => c.type), `${template.id} is in pipeline order`);
  assert.equal(new Set(template.components.map((c) => c.id)).size, template.components.length, `${template.id} ids are distinct`);
  if (template.id.startsWith("whole-")) {
    assert.equal(isWhole(template.components), true);
    assert.equal(template.components.filter((c) => c.type === "retrieval").length, 1);
    assert.equal(template.components.filter((c) => c.type === "format").length, 1);
  } else assert.equal(isWhole(template.components), false, `${template.id} is a piece`);
}
const byId = (id) => BUILTIN_TEMPLATES.find((t) => t.id === id);
assert.deepEqual(byId("whole-default").components.map((c) => c.type), ["retrieval", "format"], "the first template is the default harness");

// a whole template replaces the draft; a piece is added to it
assert.equal(applyVerb(byId("whole-web")), "불러오기");
assert.equal(applyVerb(byId("piece-web")), "붙이기");
const draft = update(add(base, { ...newComponent("instruction"), params: { text: "keep me", position: "before" } }), "retrieval", { params: { top_k: 3 } });
const replaced = applyTemplate(draft, byId("whole-web"));
assert.deepEqual(replaced.map((c) => c.type), ["retrieval", "filter", "format", "instruction"]);
assert.equal(replaced[0].params.top_k, 20, "the template's retrieval, not the draft's");
assert.equal(replaced.some((c) => draft.some((d) => d.id === c.id)), false, "a replacement has new ids");

const withFilter = applyTemplate(draft, byId("piece-web"));
assert.deepEqual(withFilter.map((c) => c.type), ["retrieval", "filter", "format", "instruction"]);
assert.equal(withFilter[0].params.top_k, 3, "a piece leaves the draft's retrieval alone");
assert.deepEqual(withFilter[1].params.include_cwe, ["CWE-89", "CWE-79", "CWE-22"]);
assert.equal(draft.length, 3, "the draft is not modified");
const twice = applyTemplate(withFilter, byId("piece-web"));
assert.equal(twice.filter((c) => c.type === "filter").length, 2, "a piece can be added twice");
assert.equal(new Set(twice.map((c) => c.id)).size, twice.length);

const reformatted = applyTemplate(draft, byId("piece-one-line"));
assert.equal(reformatted.filter((c) => c.type === "format").length, 1, "a format piece replaces the format, it does not add a second");
assert.equal(reformatted.find((c) => c.type === "format").params.max_chars, 2000);
assert.equal(reformatted.find((c) => c.type === "format").id, "format", "and keeps its place");
assert.deepEqual(allProblems(twice), [], "what a template builds is valid");
console.log("harness model ok");
