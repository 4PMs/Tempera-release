import { useMemo, useState } from "react";
import { Message } from "@/components/ui/kit";
import { Input } from "@/components/ui/input";
import type { OntoModel, OntoNode } from "./model.ts";
import { iconPath, nodeColor, typeLabel } from "./style.ts";

/** An entity in a list: the icon of its type, neutral unless the type carries colour. */
export const TypeIcon = ({ node, types }: { node: OntoNode; types: string[] }) => <svg viewBox="0 0 24 24" className="size-4 shrink-0" style={{ color: nodeColor(node, types) }} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden dangerouslySetInnerHTML={{ __html: iconPath(node.type) }} />;

/** Finds an entity by name, as LightRAG's graph search does: type a few letters, pick one, and the canvas flies to it and selects it. */
export function SearchCard({ model, types, onPick }: { model: OntoModel; types: string[]; onPick: (id: string) => void }) {
  const [query, setQuery] = useState("");
  const needle = query.trim().toLowerCase();
  const results = useMemo(
    () => (needle ? model.nodes.filter((node) => `${node.label} ${node.type}`.toLowerCase().includes(needle)).slice(0, 10) : []),
    [model, needle],
  );
  return (
    <div className="pointer-events-auto w-[20rem] rounded-lg border border-border bg-card p-3 shadow-sm">
      <Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="엔티티 검색" aria-label="엔티티 검색" />
      {needle && results.length === 0 && <div className="pt-2"><Message type="info">일치하는 엔티티가 없습니다</Message></div>}
      {results.length > 0 && (
        <ul className="m-0 mt-1 max-h-72 list-none overflow-y-auto p-0">
          {results.map((node) => (
            <li key={node.id}>
              <button type="button" onClick={() => { onPick(node.id); setQuery(""); }} className="flex w-full items-center gap-2.5 rounded-lg border-0 bg-transparent px-2 py-1.5 text-left shadow-none outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring">
                <TypeIcon node={node} types={types} />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium">{node.label}</span>
                  <span className="block truncate text-xs text-muted-foreground">{typeLabel(node.type)}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
