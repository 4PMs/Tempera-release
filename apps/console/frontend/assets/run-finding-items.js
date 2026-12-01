import { a as loadReact } from "./jsx-runtime-lBn2MXaT.js";

const { createElement: h } = loadReact();
const severityLabels = new Map(Object.entries({
  critical: "치명적", high: "높음", medium: "중간", low: "낮음", info: "정보"
}));

export function RunFindingItems({ data, assessment, children }) {
  const source = data?.reported_findings ?? assessment?.findings;
  const items = Array.isArray(source) ? source.filter(item => item && typeof item === "object") : [];
  if (!items.length) return children;

  const mapped = new Set(data?.weaknesses?.map(item => item.id));
  return h("div", null,
    h("section", { className: "mx-auto w-full max-w-[1440px] px-4 pt-4 md:px-6 md:pt-6" },
      h("h2", { className: "mb-2 text-base font-medium" }, `보고된 발견 ${items.length}건`),
      h("ul", { className: "m-0 list-none divide-y divide-border rounded-lg border border-border bg-card p-0" },
        items.map((item, index) => {
          const title = [item.title, item.name].find(value => typeof value === "string" && value.trim());
          const refs = Array.isArray(item.evidence_refs) ? item.evidence_refs.filter(ref => typeof ref === "string") : [];
          const severity = typeof item.severity === "string" ? item.severity : "";
          const classification = mapped.has(item.cwe_id) ? item.cwe_id : "CWE 미분류";
          return h("li", { key: index, className: "min-w-0 px-4 py-3" },
            h("div", { className: "break-words text-sm font-medium" }, title || `발견 ${index + 1}`),
            h("div", { className: "text-xs text-muted-foreground" },
              [classification, severity && `보고 심각도 · ${severityLabels.get(severity.toLowerCase()) ?? severity}`].filter(Boolean).join(" · ")),
            typeof item.summary === "string" && item.summary && h("p", { className: "mt-1 whitespace-pre-wrap break-words text-sm" }, item.summary),
            refs.length > 0 && h("p", { className: "mt-1 break-all text-xs text-muted-foreground" }, `증거 · ${refs.join(", ")}`)
          );
        })
      )
    ),
    mapped.size > 0 && children
  );
}
