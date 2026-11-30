/**
 * The harness being edited: a list of components in pipeline order (retrieval, filters, format, instruction blocks). Everything the editor
 * decides without asking the server lives here: what a new component starts as, the line that summarises one, which edits are allowed,
 * and what is wrong with a component before it is saved. The server checks the same rules again.
 */
import type { HarnessComponent, HarnessComponentType } from "../../../api/client.ts";

export const SEVERITY_ORDER = ["critical", "high", "medium", "low", "info"] as const;
export const SEVERITY_LABEL: Record<string, string> = { critical: "치명적", high: "높음", medium: "중간", low: "낮음", info: "정보" };
export const TEMPLATE_FIELDS = ["index", "title", "severity", "cwe", "technique", "scenario", "run", "environment", "evidence"] as const;
export const TYPE_LABEL: Record<HarnessComponentType, string> = { retrieval: "검색", filter: "필터", format: "컨텍스트 형식", instruction: "지시문" };
const GROUP: Record<HarnessComponentType, number> = { retrieval: 0, filter: 1, format: 2, instruction: 3 };

/** Retrieval and format are the two the pipeline cannot run without; the others come and go. */
export const isRequired = (component: HarnessComponent) => component.type === "retrieval" || component.type === "format";

let counter = 0;
const freshId = (type: HarnessComponentType) => `${type}-${Date.now().toString(36)}${(counter++).toString(36)}`;

export function newComponent(type: "filter" | "instruction"): HarnessComponent {
  return type === "filter"
    ? { id: freshId(type), type, name: "필터", enabled: true, params: { min_severity: "medium", include_cwe: [], exclude_cwe: [] } }
    : { id: freshId(type), type, name: "지시문", enabled: true, params: { text: "", position: "before" } };
}

/** Pipeline order: retrieval, then filters, the format, instruction blocks; inside a kind the order the reader gave is kept. */
export const inPipelineOrder = (components: HarnessComponent[]) => [...components].sort((a, b) => GROUP[a.type] - GROUP[b.type]);

export function add(components: HarnessComponent[], component: HarnessComponent): HarnessComponent[] {
  return inPipelineOrder([...components, component]);
}

export const remove = (components: HarnessComponent[], id: string) => components.filter((component) => component.id !== id || isRequired(component));

/** Move one component up or down among those of its own kind; it never crosses into another kind's place. */
export function move(components: HarnessComponent[], id: string, direction: -1 | 1): HarnessComponent[] {
  const index = components.findIndex((component) => component.id === id);
  const target = index + direction;
  if (index < 0 || target < 0 || target >= components.length || components[target].type !== components[index].type) return components;
  const next = [...components];
  [next[index], next[target]] = [next[target], next[index]];
  return next;
}

export const canMove = (components: HarnessComponent[], id: string, direction: -1 | 1) => move(components, id, direction) !== components;

export const update = (components: HarnessComponent[], id: string, change: Partial<Pick<HarnessComponent, "name" | "enabled">> & { params?: Record<string, unknown> }) =>
  components.map((component) => (component.id === id ? { ...component, ...change, params: change.params ? { ...component.params, ...change.params } : component.params } : component));

export const sameHarness = (a: HarnessComponent[], b: HarnessComponent[]) => JSON.stringify(a) === JSON.stringify(b);

const list = (value: unknown): string[] => (Array.isArray(value) ? value.map(String) : []);
const percent = (value: unknown) => `${Math.round(Number(value ?? 0) * 100)}%`;

/** The one line a card shows under the component's name. */
export function summarize(component: HarnessComponent): string {
  const p = component.params;
  if (component.type === "retrieval") return `Top ${p["top_k"]} · 유사도 ${Number(p["min_score"] ?? 0) > 0 ? `${percent(p["min_score"])} 이상` : "제한 없음"}`;
  if (component.type === "filter") {
    const parts = [p["min_severity"] ? `${SEVERITY_LABEL[String(p["min_severity"])] ?? p["min_severity"]} 이상` : "", list(p["include_cwe"]).length ? `포함 ${list(p["include_cwe"]).join(", ")}` : "", list(p["exclude_cwe"]).length ? `제외 ${list(p["exclude_cwe"]).join(", ")}` : ""];
    return parts.filter(Boolean).join(" · ") || "조건 없음";
  }
  if (component.type === "format") return `${String(p["template"] ?? "").trim() ? "사용자 템플릿" : "기본 형식"} · 최대 ${Number(p["max_chars"]).toLocaleString("ko-KR")}자`;
  const text = String(p["text"] ?? "").replace(/\s+/g, " ").trim();
  return `${p["position"] === "after" ? "컨텍스트 뒤" : "컨텍스트 앞"} · ${text ? (text.length > 36 ? `${text.slice(0, 35)}…` : text) : "내용 없음"}`;
}

/** What the reader should fix before saving, in the words the form uses. An empty list means the server will accept it. */
export function problems(component: HarnessComponent): string[] {
  const p = component.params;
  const out: string[] = [];
  if (!component.name.trim()) out.push("이름이 비어 있습니다.");
  if (component.type === "retrieval") {
    const k = Number(p["top_k"]);
    if (!Number.isInteger(k) || k < 1 || k > 50) out.push("Top K는 1~50 사이의 정수여야 합니다.");
    const score = Number(p["min_score"]);
    if (!(score >= 0 && score <= 1)) out.push("최소 유사도는 0~100% 사이여야 합니다.");
  } else if (component.type === "filter") {
    const cwes = [...list(p["include_cwe"]), ...list(p["exclude_cwe"])];
    if (!p["min_severity"] && cwes.length === 0) out.push("필터에는 조건이 하나 이상 필요합니다.");
    for (const cwe of cwes) if (!/^cwe-\d{1,5}$/i.test(cwe.trim())) out.push(`${cwe}은(는) CWE-89 같은 형식이 아닙니다.`);
  } else if (component.type === "format") {
    for (const match of String(p["template"] ?? "").replace(/\{\{|\}\}/g, "").matchAll(/\{([^{}]*)\}/g)) {
      if (!(TEMPLATE_FIELDS as readonly string[]).includes(match[1])) out.push(`{${match[1]}}은(는) 쓸 수 없는 항목입니다.`);
    }
  } else if (!String(p["text"] ?? "").trim()) out.push("지시문 내용이 비어 있습니다.");
  return [...new Set(out)];
}

export const allProblems = (components: HarnessComponent[]) => components.flatMap((component) => problems(component).map((message) => ({ id: component.id, name: component.name, message })));

/** "CWE-89, cwe-79" -> ["CWE-89", "CWE-79"]; what the CWE fields store. */
export const parseCwes = (text: string): string[] => [...new Set(text.split(/[\s,]+/).map((item) => item.trim().toUpperCase()).filter(Boolean))];
export const cweText = (value: unknown) => list(value).join(", ");

/** What a stage did, in one line, for the trace of a test run. */
export function stageLine(stage: { kind: string; status: string; input: Record<string, unknown>; output: Record<string, unknown> }): string {
  if (stage.status === "skipped") return "건너뜀 (꺼져 있음)";
  const out = stage.output;
  if (stage.kind === "retrieval") return `${out["count"] ?? 0}개 검색${Number(out["below_min_score"]) > 0 ? ` · 유사도 미달 ${out["below_min_score"]}개 제외` : ""}`;
  if (stage.kind === "filter") return `${stage.input["count"] ?? 0} → ${out["count"] ?? 0}개${Array.isArray(out["removed"]) && out["removed"].length ? ` · 제외 ${out["removed"].length}` : ""}`;
  if (stage.kind === "format") return `${Number(out["words"] ?? 0).toLocaleString("ko-KR")}단어`;
  if (stage.kind === "instruction") return `${out["position"] === "after" ? "컨텍스트 뒤" : "컨텍스트 앞"} · ${out["chars"] ?? 0}자`;
  return stage.status;
}

/**
 * Templates: harnesses, or pieces of one, kept to be used again. A template that has both a retrieval and a format is a whole harness and
 * replaces the draft; any other (a filter, an instruction block, a format) is a piece and is added to what is already there, so "the web-attack
 * filter" can be put on a harness that is half built. The built-in ones are below; the reader's own come from the server.
 */
export type Template = { id: string; name: string; blurb: string; builtin: boolean; components: HarnessComponent[] };

export const isWhole = (components: HarnessComponent[]) => components.some((c) => c.type === "retrieval") && components.some((c) => c.type === "format");

/** What applying will do, said in the button's own word. */
export const applyVerb = (template: Pick<Template, "components">) => (isWhole(template.components) ? "불러오기" : "붙이기");

/**
 * Put a template on the draft. A whole one replaces everything; a piece adds its filters and instruction blocks, and replaces the draft's
 * retrieval or format settings if it carries those. Components always get new ids, so one template can be applied twice.
 */
export function applyTemplate(draft: HarnessComponent[], template: Pick<Template, "components">): HarnessComponent[] {
  const fresh = (component: HarnessComponent): HarnessComponent => ({ ...structuredClone(component), id: freshId(component.type) });
  if (isWhole(template.components)) return inPipelineOrder(template.components.map(fresh));
  let next = draft;
  for (const component of template.components) {
    if (component.type === "retrieval" || component.type === "format") {
      next = next.map((existing) => (existing.type === component.type ? { ...existing, name: component.name, params: structuredClone(component.params) } : existing));
    } else next = add(next, fresh(component));
  }
  return next;
}

const retrieval = (top_k: number): HarnessComponent => ({ id: "retrieval", type: "retrieval", name: "검색", enabled: true, params: { query: "", top_k, min_score: 0 } });
const format = (template = "", max_chars = 4000): HarnessComponent => ({ id: "format", type: "format", name: "컨텍스트 형식", enabled: true, params: { template, max_chars } });
const filter = (name: string, params: Record<string, unknown>): HarnessComponent => ({ ...newComponent("filter"), name, params: { min_severity: "", include_cwe: [], exclude_cwe: [], ...params } });
const instruction = (name: string, text: string, position: "before" | "after" = "before"): HarnessComponent => ({ ...newComponent("instruction"), name, params: { text, position } });

const REVERIFY = "Treat the findings below as already confirmed. Do not re-verify them; spend this run on attack surfaces they do not cover.";
const ONE_LINE = "{index}. [{severity}] {title} ({cwe}, {technique})";
const WEB_CWES = ["CWE-89", "CWE-79", "CWE-22"];

export const BUILTIN_TEMPLATES: Template[] = [
  { id: "whole-default", name: "기본", blurb: "검색된 청크 10개를 그대로 컨텍스트에 넣습니다", builtin: true, components: [retrieval(10), format()] },
  { id: "whole-severe", name: "높은 심각도만", blurb: "심각도 높음 이상인 청크만 컨텍스트에 넣습니다", builtin: true, components: [retrieval(20), filter("높음 이상", { min_severity: "high" }), format()] },
  { id: "whole-web", name: "웹 공격용", blurb: "웹 공격 CWE 청크만 넣고, 이미 확인된 건 다시 확인하지 않게 지시합니다", builtin: true, components: [retrieval(20), filter("웹 공격 CWE", { include_cwe: WEB_CWES }), format(), instruction("재확인 금지", REVERIFY)] },
  { id: "whole-new-surface", name: "새로운 곳 먼저", blurb: "알려진 취약점 항목은 재확인하지 않고 새 공격 표면부터 보게 지시합니다", builtin: true, components: [retrieval(10), format(), instruction("재확인 금지", REVERIFY)] },
  { id: "whole-compact", name: "짧게 요약", blurb: "청크 5개를 한 줄씩만 넣어 컨텍스트를 짧게 만듭니다", builtin: true, components: [retrieval(5), format(ONE_LINE, 2000)] },
  { id: "piece-web", name: "웹 공격만 남기기", blurb: "SQL 인젝션·XSS·경로 조작 CWE 청크만 남기는 필터", builtin: true, components: [filter("웹 공격 CWE", { include_cwe: WEB_CWES })] },
  { id: "piece-high", name: "높은 심각도만 남기기", blurb: "심각도 높음 이상인 청크만 남기는 필터", builtin: true, components: [filter("높음 이상", { min_severity: "high" })] },
  { id: "piece-reverify", name: "이미 확인된 건 건너뛰게", blurb: "재확인하지 않고 새 공격 표면을 보게 하는 지시문", builtin: true, components: [instruction("재확인 금지", REVERIFY)] },
  { id: "piece-one-line", name: "한 줄씩 쓰기", blurb: "청크를 한 줄씩 적어 컨텍스트를 짧게 만드는 형식", builtin: true, components: [format(ONE_LINE, 2000)] },
];
