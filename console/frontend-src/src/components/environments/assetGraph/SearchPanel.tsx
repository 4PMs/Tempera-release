import { useMemo, useState } from "react";
import { t } from "@/i18n";
import { Message, Select } from "@/components/ui/kit";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import { NODE_KINDS, type GraphModel, type GraphNode } from "./model.ts";
import { KIND_COLOR, KIND_LABEL, iconPath, nodeColor } from "./style.ts";

type Tab = "search" | "path";

/** A node in a list: its kind's icon, in the severity colour when it has one. */
export const NodeIcon = ({ node }: { node: GraphNode }) => <svg viewBox="0 0 24 24" className="size-4 shrink-0" style={{ color: nodeColor(node) }} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden dangerouslySetInnerHTML={{ __html: iconPath(node.kind) }} />;
const dot = (node: GraphNode) => <NodeIcon node={node} />;
const byKind = (a: GraphNode, b: GraphNode) => NODE_KINDS.indexOf(a.kind) - NODE_KINDS.indexOf(b.kind) || a.label.localeCompare(b.label);

/**
 * BloodHound's search card, floating over the canvas: find a node by name, or ask for the shortest path between two. Choosing a result selects
 * it on the canvas (and flies there); a path is drawn on the canvas and listed here, step by step.
 */
export function SearchPanel({ model, onPick, path, onFindPath, onClearPath, from, to, onFrom, onTo }: {
  model: GraphModel;
  onPick: (id: string) => void;
  path: { nodes: string[]; found: boolean } | null;
  onFindPath: () => void;
  onClearPath: () => void;
  from: string;
  to: string;
  onFrom: (id: string) => void;
  onTo: (id: string) => void;
}) {
  const [tab, setTab] = useState<Tab>("search");
  const [query, setQuery] = useState("");
  const sorted = useMemo(() => [...model.nodes].sort(byKind), [model]);
  const byId = useMemo(() => new Map(model.nodes.map((node) => [node.id, node])), [model]);
  const needle = query.trim().toLowerCase();
  const results = useMemo(() => (needle ? sorted.filter((node) => `${node.label} ${node.detail ?? ""}`.toLowerCase().includes(needle)).slice(0, 12) : []), [needle, sorted]);

  return (
    <div className="pointer-events-auto w-[22rem] rounded-lg border border-border bg-card shadow-sm">
      <div role="tablist" aria-label={t("검색 방식")} className="flex gap-4 border-b border-border px-3">
        {([["search", t("검색")], ["path", t("경로")]] as const).map(([value, label]) => (
          <button key={value} type="button" role="tab" aria-selected={tab === value} onClick={() => setTab(value)} className={cn("-mb-px h-9 border-0 border-b-2 bg-transparent px-0.5 text-sm shadow-none outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring", tab === value ? "border-primary font-medium text-foreground" : "border-transparent text-muted-foreground hover:text-foreground")}>{label}</button>
        ))}
      </div>
      {tab === "search" ? (
        <div className="flex flex-col gap-2 p-3">
          <Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={t("환경, CWE, 호스트, 기법, 시나리오")} aria-label={t("노드 검색")} />
          {needle && results.length === 0 && <Message type="info">{t("일치하는 노드가 없습니다")}</Message>}
          {results.length > 0 && (
            <ul className="m-0 max-h-72 list-none overflow-y-auto p-0">
              {results.map((node) => (
                <li key={node.id}>
                  <button type="button" onClick={() => onPick(node.id)} className="flex w-full items-center gap-2.5 rounded-lg border-0 bg-transparent px-2 py-1.5 text-left shadow-none outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring">
                    {dot(node)}
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-medium">{node.label}</span>
                      <span className="block truncate text-xs text-muted-foreground">{[t(KIND_LABEL[node.kind]), node.detail].filter(Boolean).join(" · ")}</span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : (
        <div className="flex flex-col gap-2 p-3">
          {([[t("시작"), from, onFrom], [t("끝"), to, onTo]] as const).map(([label, value, set]) => (
            <Select key={label} filter value={value} placeholder={label} aria-label={label} onChange={(_event: unknown, change: { value?: string | number | boolean }) => set(String(change.value ?? ""))}>
              {sorted.map((node) => <Select.Option key={node.id} value={node.id} label={`${t(KIND_LABEL[node.kind])} · ${node.label}`} />)}
            </Select>
          ))}
          <div className="flex gap-2">
            <Button disabled={!from || !to} onClick={onFindPath}>{t("경로 찾기")}</Button>
            <Button variant="outline" disabled={!path && !from && !to} onClick={onClearPath}>{t("지우기")}</Button>
          </div>
          {path && !path.found && <Message type="warning">{t("두 노드를 잇는 경로가 없습니다")}</Message>}
          {path?.found && (
            <ol className="m-0 flex list-none flex-col gap-0.5 p-0">
              <li className="px-2 pb-1 text-xs opacity-70">{t("{n}단계", { n: path.nodes.length - 1 })}</li>
              {path.nodes.map((id, index) => {
                const node = byId.get(id);
                if (!node) return null;
                return (
                  <li key={id}>
                    <button type="button" onClick={() => onPick(id)} className="flex w-full items-center gap-2.5 rounded-md border-0 bg-transparent px-2 py-1 text-left shadow-none outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring">
                      <span className="w-4 shrink-0 text-right text-xs tabular-nums opacity-60">{index + 1}</span>
                      {dot(node)}
                      <span className="min-w-0 flex-1 truncate text-sm">{node.label}</span>
                      <span className="shrink-0 text-xs opacity-60">{t(KIND_LABEL[node.kind])}</span>
                    </button>
                  </li>
                );
              })}
            </ol>
          )}
        </div>
      )}
    </div>
  );
}

export const kindDot = (kind: keyof typeof KIND_COLOR) => <i className="inline-block size-2.5 shrink-0 rounded-full" style={{ background: KIND_COLOR[kind] }} aria-hidden />;
