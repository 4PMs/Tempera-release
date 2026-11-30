import type { HarnessComponent } from "../../../api/client.ts";
import { allProblems, inPipelineOrder, TEMPLATE_FIELDS } from "./model.ts";

export const configJson = (components: HarnessComponent[]) => JSON.stringify({ components }, null, 2);
const object = (value: unknown): value is Record<string, unknown> => value !== null && typeof value === "object" && !Array.isArray(value);
const keys: Record<string, string[]> = {
  retrieval: ["query", "top_k", "min_score"], filter: ["min_severity", "include_cwe", "exclude_cwe"],
  format: ["template", "max_chars"], instruction: ["text", "position"],
};

/** Import the same component schema the runtime executes; never silently drop unknown fields. */
export function parseConfigJson(text: string): HarnessComponent[] {
  let value: unknown;
  try { value = JSON.parse(text); } catch { throw new Error("JSON 문법을 확인하세요. 쉼표·따옴표·괄호가 올바르지 않습니다"); }
  if (object(value)) {
    if (Object.keys(value).some((key) => key !== "components")) throw new Error("최상위 객체에는 components만 사용할 수 있습니다");
    value = value.components;
  }
  if (!Array.isArray(value) || value.length < 2 || value.length > 20) throw new Error("구성 요소는 검색·컨텍스트 형식을 포함해 2~20개여야 합니다");
  const ids = new Set<string>();
  const components = value.map((item, index) => {
    const fail = (message: string): never => { throw new Error(`${index + 1}번 구성 요소: ${message}`); };
    if (!object(item)) return fail("객체여야 합니다");
    if (Object.keys(item).some((key) => !["id", "type", "name", "enabled", "params"].includes(key))) return fail("지원하지 않는 속성이 있습니다");
    if (typeof item.id !== "string" || !item.id.trim() || ids.has(item.id)) return fail("id는 비어 있지 않은 고유 문자열이어야 합니다");
    ids.add(item.id);
    if (typeof item.type !== "string" || !Object.hasOwn(keys, item.type)) return fail("type은 retrieval, filter, format, instruction 중 하나여야 합니다");
    if (typeof item.name !== "string" || !item.name.trim() || item.name.length > 60) return fail("name은 1~60자여야 합니다");
    if (typeof item.enabled !== "boolean") return fail("enabled는 true 또는 false여야 합니다");
    if (!object(item.params)) return fail("params는 객체여야 합니다");
    const p = item.params;
    if (Object.keys(p).some((key) => !keys[item.type as string].includes(key))) return fail("params에 지원하지 않는 속성이 있습니다");
    const textField = (key: string, max: number) => {
      if (typeof p[key] !== "string" || (p[key] as string).length > max) fail(`${key}는 ${max}자 이하 문자열이어야 합니다`);
    };
    const numberField = (key: string, min: number, max: number, integer = false) => {
      const n = p[key];
      if (typeof n !== "number" || n < min || n > max || (integer && !Number.isInteger(n))) fail(`${key}는 ${min}~${max} 범위의 ${integer ? "정수" : "숫자"}여야 합니다`);
    };
    if (item.type === "retrieval") { textField("query", 500); numberField("top_k", 1, 50, true); numberField("min_score", 0, 1); }
    if (item.type === "filter") {
      if (typeof p.min_severity !== "string" || !["", "critical", "high", "medium", "low", "info"].includes(p.min_severity)) fail("min_severity 값이 올바르지 않습니다");
      for (const key of ["include_cwe", "exclude_cwe"]) {
        const list = p[key];
        if (!Array.isArray(list) || list.length > 50 || list.some((cwe) => typeof cwe !== "string" || !/^CWE-\d{1,5}$/i.test(cwe))) fail(`${key}는 CWE ID 배열이어야 합니다`);
      }
    }
    if (item.type === "format") {
      textField("template", 2000); numberField("max_chars", 200, 20000, true);
      const template = p.template as string;
      // The runtime accepts simple named fields and escaped literal braces, without format specifiers.
      const unescaped = template.replace(/\{\{|\}\}/g, "");
      const remainder = unescaped.replace(/\{([^{}]+)\}/g, (_match, name: string) => {
        if (!(TEMPLATE_FIELDS as readonly string[]).includes(name)) fail(`지원하지 않는 템플릿 필드: ${name}`);
        return "";
      });
      if (/[{}]/.test(remainder)) fail("template의 중괄호가 올바르지 않습니다");
    }
    if (item.type === "instruction") { textField("text", 4000); if (!["before", "after"].includes(String(p.position))) fail("position은 before 또는 after여야 합니다"); }
    return item as HarnessComponent;
  });
  for (const type of ["retrieval", "format"]) if (components.filter((item) => item.type === type).length !== 1) throw new Error(`구성 요소 ${type}는 정확히 하나여야 합니다`);
  const issues = allProblems(components);
  if (issues.length) throw new Error(`${issues[0].name}: ${issues[0].message}`);
  return inPipelineOrder(components);
}
