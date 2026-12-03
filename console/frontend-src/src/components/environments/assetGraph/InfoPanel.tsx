import { useMemo } from "react";
import { t } from "@/i18n";
import { Button } from "@/components/ui/button";
import { NodeIcon } from "./SearchPanel.tsx";
import { BAND_ORDER, type Adjacency, type GraphEdge, type GraphModel, type GraphNode, type RelationKind } from "./model.ts";
import { BAND_LABEL, KIND_LABEL, RELATION_IN, RELATION_OUT, nodeColor, nodeImage } from "./style.ts";

const STATUS_LABEL: Record<string, string> = { open: "열린 상태", fixed: "수정됨", awaiting_retest: "재테스트 대기", not_reached: "목표 미도달", unmeasured: "측정 안 됨" };
const RELATION_ORDER: RelationKind[] = ["exposes", "weak_to", "classified_as", "reached_via", "tested_by"];

/** What an edge adds next to the neighbour it leads to: the status of a weakness in that environment, how often it was reached. */
const edgeNote = (edge: GraphEdge): string => {
  if (edge.relation !== "weak_to") return "";
  const parts: string[] = [];
  if (edge.props["status"]) parts.push(t(STATUS_LABEL[String(edge.props["status"])] ?? String(edge.props["status"])));
  if (edge.props["evaluated"]) parts.push(`${edge.props["reached"] ?? 0}/${edge.props["evaluated"]}`);
  return parts.join(" · ");
};

function Group({ title, items, onPick }: { title: string; items: Array<{ node: GraphNode; note: string }>; onPick: (id: string) => void }) {
  return (
    <section className="flex flex-col">
      <h3 className="m-0 px-4 pb-1 pt-3 text-xs font-semibold text-muted-foreground">{title} <span className="tabular-nums">{items.length}</span></h3>
      <ul className="m-0 max-h-56 list-none overflow-y-auto p-0">
        {items.map(({ node, note }) => (
          <li key={node.id}>
            <button type="button" onClick={() => onPick(node.id)} className="flex w-full items-center gap-2.5 rounded-none border-0 bg-transparent px-4 py-1.5 text-left shadow-none outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring">
              <NodeIcon node={node} />
              <span className="min-w-0 flex-1 truncate text-sm">{node.label}{node.detail && node.kind !== "environment" ? <span className="opacity-60"> · {node.detail}</span> : null}</span>
              {note && <span className="shrink-0 text-xs opacity-70">{note}</span>}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

/**
 * BloodHound's selected-item panel: what the node is, its properties, and every relation it has, grouped, each neighbour a link to go on from.
 * Nothing is computed here that the graph does not already say.
 */
export function InfoPanel({ model, adjacency, node, onPick, onClose, onFrom, onTo, onOpenEnv }: {
  model: GraphModel;
  adjacency: Adjacency;
  node: GraphNode;
  onPick: (id: string) => void;
  onClose: () => void;
  onFrom: (id: string) => void;
  onTo: (id: string) => void;
  onOpenEnv?: (name: string) => void;
}) {
  const byId = useMemo(() => new Map(model.nodes.map((item) => [item.id, item])), [model]);
  const groups = useMemo(() => {
    const out: Array<{ key: string; title: string; items: Array<{ node: GraphNode; note: string }> }> = [];
    for (const relation of RELATION_ORDER) {
      const leaving = (adjacency.out.get(node.id) ?? []).filter((edge) => edge.relation === relation);
      const arriving = (adjacency.into.get(node.id) ?? []).filter((edge) => edge.relation === relation);
      if (leaving.length) out.push({ key: `out:${relation}`, title: t(RELATION_OUT[relation]), items: leaving.flatMap((edge) => { const other = byId.get(edge.target); return other ? [{ node: other, note: edgeNote(edge) }] : []; }) });
      if (arriving.length) out.push({ key: `in:${relation}`, title: t(RELATION_IN[relation]), items: arriving.flatMap((edge) => { const other = byId.get(edge.source); return other ? [{ node: other, note: edgeNote(edge) }] : []; }) });
    }
    return out;
  }, [adjacency, byId, node.id]);
  const props = Object.entries(node.props).filter(([, value]) => value !== null && value !== "" && value !== undefined && value !== node.detail && value !== node.label);
  const color = nodeColor(node);

  return (
    <aside className="pointer-events-auto flex max-h-full w-[22rem] flex-col overflow-hidden rounded-lg border border-border bg-card shadow-sm" aria-label={t("선택한 노드")}>
      <header className="flex items-start gap-3 border-b border-border p-4">
        <img src={nodeImage(node.kind, color)} alt="" className="size-10 shrink-0" />
        <div className="min-w-0 flex-1">
          <p className="m-0 text-xs opacity-70">{t(KIND_LABEL[node.kind])}{node.band ? ` · ${t(BAND_LABEL[node.band])}` : ""}</p>
          <h2 className="m-0 break-words text-base font-semibold leading-snug">{node.label}</h2>
          {node.detail && <p className="m-0 mt-0.5 break-words text-sm opacity-75">{node.detail}</p>}
        </div>
        <Button variant="ghost" size="sm" onClick={onClose}>{t("닫기")}</Button>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto pb-3">
        {props.length > 0 && (
          <dl className="m-0 grid grid-cols-[6rem_minmax(0,1fr)] gap-x-3 gap-y-1.5 px-4 py-3 text-sm">
            {props.map(([name, value]) => (
              <div key={name} className="contents">
                <dt className="opacity-65">{name}</dt>
                <dd className="m-0 break-words">{typeof value === "boolean" ? (value ? t("예") : t("아니요")) : name === "등급" && BAND_ORDER.includes(value as never) ? t(BAND_LABEL[value as keyof typeof BAND_LABEL]) : String(value)}</dd>
              </div>
            ))}
          </dl>
        )}
        {groups.map((group) => <Group key={group.key} title={group.title} items={group.items} onPick={onPick} />)}
      </div>
      <footer className="flex flex-wrap gap-2 border-t border-border p-3">
        <Button variant="outline" onClick={() => onFrom(node.id)}>{t("경로 시작")}</Button>
        <Button variant="outline" onClick={() => onTo(node.id)}>{t("경로 끝")}</Button>
        {node.kind === "environment" && onOpenEnv && <Button onClick={() => onOpenEnv(node.label)}>{t("환경 열기")}</Button>}
      </footer>
    </aside>
  );
}
