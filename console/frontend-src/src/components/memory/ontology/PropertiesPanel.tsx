import { useMemo } from "react";
import { Button } from "@/components/ui/button";
import { TypeIcon } from "./SearchCard.tsx";
import { type Adjacency, type OntoModel, type OntoNode } from "./model.ts";
import { RELATION_IN_LABEL, relationLabel, typeLabel } from "./style.ts";
import { SeverityBadge } from "../knowledge/shared";

const HEADER = /^(title|cwe|severity|technique|environment|scenario)\s*:/i;
const PROP_LABEL: Record<string, string> = { severity: "심각도", cwe_id: "CWE", technique_id: "ATT&CK 기법", run_id: "Run", runs: "Run 수", findings: "취약점 항목 수", cwe: "CWE", indexed_at: "인덱싱" };
const HIDDEN_PROPS = new Set(["enabled"]);

/** A finding's description starts with the fields the indexer prepended; the panel shows those as properties, so only the prose is kept. */
function proseOf(node: OntoNode): string {
  const kept = node.description.split(/\s\|\s/).filter((part) => !HEADER.test(part.trim()) && part.trim() !== node.label.trim());
  return kept.join(" | ").trim();
}

function Group({ title, items, types, onPick }: { title: string; items: Array<{ node: OntoNode; note: string }>; types: string[]; onPick: (id: string) => void }) {
  return (
    <section className="flex flex-col">
      <h3 className="m-0 px-4 pb-1 pt-3 text-xs font-semibold opacity-70">{title} <span className="tabular-nums">{items.length}</span></h3>
      <ul className="m-0 max-h-56 list-none overflow-y-auto p-0">
        {items.map(({ node, note }) => (
          <li key={node.id}>
            <button type="button" onClick={() => onPick(node.id)} className="flex w-full items-center gap-2.5 rounded-none border-0 bg-transparent px-4 py-1.5 text-left shadow-none outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring">
              <TypeIcon node={node} types={types} />
              <span className="min-w-0 flex-1 truncate text-sm">{node.label}</span>
              {note && <span className="shrink-0 text-xs opacity-70">{note}</span>}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

/**
 * LightRAG's properties panel for the selected entity: what it is, how much evidence backs it, where it came from, and every relation it has,
 * grouped by name, each neighbour a link to go on from.
 */
export function PropertiesPanel({ model, adjacency, types, node, onPick, onClose }: { model: OntoModel; adjacency: Adjacency; types: string[]; node: OntoNode; onPick: (id: string) => void; onClose: () => void }) {
  const byId = useMemo(() => new Map(model.nodes.map((item) => [item.id, item])), [model]);
  const groups = useMemo(() => {
    const out = new Map<string, { title: string; items: Array<{ node: OntoNode; note: string }> }>();
    const add = (key: string, title: string, other: OntoNode | undefined, note: string) => {
      if (!other) return;
      const group = out.get(key) ?? { title, items: [] };
      group.items.push({ node: other, note });
      out.set(key, group);
    };
    for (const edge of adjacency.out.get(node.id) ?? []) add(`out:${edge.relation}`, relationLabel(edge.relation), byId.get(edge.target), edge.relation === "similar" ? `${Math.round(edge.weight * 100)}%` : edge.enabled ? "" : "검색에서 제외");
    for (const edge of adjacency.into.get(node.id) ?? []) add(`in:${edge.relation}`, RELATION_IN_LABEL[edge.relation] ?? relationLabel(edge.relation), byId.get(edge.source), edge.relation === "similar" ? `${Math.round(edge.weight * 100)}%` : edge.enabled ? "" : "검색에서 제외");
    return [...out.entries()];
  }, [adjacency, byId, node.id]);
  const props = Object.entries(node.props).filter(([name, value]) => !HIDDEN_PROPS.has(name) && value !== null && value !== "" && value !== undefined);
  const prose = proseOf(node);

  return (
    <aside className="pointer-events-auto flex max-h-full w-[22rem] flex-col overflow-hidden rounded-lg border border-border bg-card shadow-sm" aria-label="선택한 엔티티">
      <header className="flex items-start gap-3 border-b border-border p-4">
        <span className="mt-0.5"><TypeIcon node={node} types={types} /></span>
        <div className="min-w-0 flex-1">
          <p className="m-0 text-xs opacity-70">{typeLabel(node.type)}</p>
          <h2 className="m-0 break-words text-base font-semibold leading-snug">{node.label}</h2>
        </div>
        <Button variant="ghost" size="sm" onClick={onClose}>닫기</Button>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto pb-3">
        <dl className="m-0 grid grid-cols-[6rem_minmax(0,1fr)] gap-x-3 gap-y-1.5 px-4 py-3 text-sm">
          <dt className="opacity-65">검색</dt><dd className="m-0">{node.enabled ? "사용 중" : "제외됨"}</dd>
          <dt className="opacity-65">근거 청크</dt><dd className="m-0 tabular-nums">{node.evidence}</dd>
          {props.map(([name, value]) => (<div key={name} className="contents"><dt className="opacity-65">{PROP_LABEL[name] ?? name}</dt><dd className="m-0 break-words">{name === "severity" ? <SeverityBadge severity={String(value)} /> : String(value)}</dd></div>))}
          {node.sources.length > 0 && (<><dt className="opacity-65">출처 Run</dt><dd className="m-0 whitespace-pre-line break-all font-mono text-xs">{node.sources.slice(0, 4).join("\n")}{node.sources.length > 4 ? `\n외 ${node.sources.length - 4}` : ""}</dd></>)}
        </dl>
        {prose && <p className="m-0 whitespace-pre-line break-words border-t border-border px-4 py-3 text-sm leading-snug opacity-80">{prose}</p>}
        {groups.map(([key, group]) => <Group key={key} title={group.title} items={group.items} types={types} onPick={onPick} />)}
      </div>
    </aside>
  );
}
