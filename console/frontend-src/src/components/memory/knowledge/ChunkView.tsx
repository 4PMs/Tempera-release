import { useEffect, useMemo, useState } from "react";
import { api, type MemoryDocument, type MemoryFinding, type MemoryRunProvenance } from "@/api/client";
import { Checkbox } from "@/components/ui/field";
import { Breadcrumbs, Button, Message, Search, Select, Switch } from "@/components/ui/kit";
import { SeverityBadge, VerificationBadge, bodyOf, cweOf, evidenceOf, isEnabled, linkLine, linkNames, linksOf, relTime, severityRank } from "./shared";
import { cn } from "@/lib/utils";
import { useKorean } from "@/lib/koreanText";

type Filter = "all" | "enabled" | "disabled";

/**
 * The chunks of one document, as RAGFlow lays them out: a card for each, with the text first and its on/off switch in the corner, a search
 * over them, and bulk actions on the ones ticked.
 */
export function ChunkView({ document, chunks, busy, onBack, onOpen, onToggle, onBulk, onDelete }: {
  document: MemoryDocument;
  chunks: MemoryFinding[];
  busy: boolean;
  onBack: () => void;
  onOpen: (chunk: MemoryFinding) => void;
  onToggle: (chunk: MemoryFinding) => void;
  onBulk: (chunks: MemoryFinding[], enabled: boolean) => void;
  onDelete: (chunks: MemoryFinding[]) => void;
}) {
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const [ticked, setTicked] = useState<Set<number>>(new Set());
  const [provenance, setProvenance] = useState<MemoryRunProvenance | null>(null);
  useEffect(() => {
    if (chunks.length > 0) { setProvenance(null); return; }
    let active = true;
    api.getMemoryRunProvenance(document.document_id)
      .then((result) => { if (active) setProvenance(result); })
      .catch(() => { if (active) setProvenance(null); });
    return () => { active = false; };
  }, [document.document_id, chunks.length]);
  const ko = useKorean([document.name, ...chunks.flatMap((chunk) => [chunk.title, bodyOf(chunk)])]);

  const shown = useMemo(() => {
    const term = query.trim().toLowerCase();
    return chunks
      .filter((chunk) => (filter === "all" || (filter === "enabled") === isEnabled(chunk))
        && (!term || [chunk.title, chunk.body, ko(chunk.title), ko(bodyOf(chunk)), cweOf(chunk), chunk.technique_id, linkNames(linksOf(chunk))].some((value) => value?.toLowerCase().includes(term))))
      .sort((a, b) => severityRank(a.severity) - severityRank(b.severity));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chunks, query, filter, ko]);
  const selectable = shown.filter((chunk) => chunk.id != null);
  const picked = selectable.filter((chunk) => ticked.has(chunk.id as number));
  const allTicked = selectable.length > 0 && picked.length === selectable.length;
  const flip = (id: number) => setTicked((current) => { const next = new Set(current); if (next.has(id)) next.delete(id); else next.add(id); return next; });

  return (
    <div className="flex flex-col gap-4">
      <Breadcrumbs onClick={(event: { preventDefault: () => void }, data: { to: string }) => { event.preventDefault(); if (data.to === "#list") onBack(); }}>
        <Breadcrumbs.Item label="문서" to="#list" />
        <Breadcrumbs.Item label={ko(document.name)} to="#current" />
      </Breadcrumbs>
      <p className="m-0 flex flex-wrap items-baseline gap-x-4 gap-y-1 text-xs text-muted-foreground"><span>{document.environment}</span><span className="min-w-0 break-all">원본 Run <code className="ml-1 font-mono">{document.document_id}</code></span></p>
      <div className="flex flex-wrap items-center gap-2">
        <Search inline value={query} onChange={(_event: unknown, change: { value: string }) => setQuery(change.value)} placeholder="청크 검색" style={{ width: 260, flex: "none" }} />
        <Select inline value={filter} onChange={(_event: unknown, change: { value?: string | number | boolean }) => setFilter(String(change.value) as Filter)} style={{ width: 150, flex: "none" }}>
          <Select.Option value="all" label="모든 상태" />
          <Select.Option value="enabled" label="사용 중" />
          <Select.Option value="disabled" label="제외됨" />
        </Select>
        <Checkbox checked={allTicked} onChange={(on) => setTicked(on ? new Set(selectable.map((chunk) => chunk.id as number)) : new Set())}>전체 선택</Checkbox>
        {picked.length > 0 && (
          <>
            <span className="text-sm tabular-nums text-muted-foreground">{picked.length}개 선택</span>
            <Button appearance="secondary" label="사용" disabled={busy} onClick={() => onBulk(picked, true)} />
            <Button appearance="secondary" label="제외" disabled={busy} onClick={() => onBulk(picked, false)} />
            <Button appearance="destructive" label="삭제" disabled={busy} onClick={() => { onDelete(picked); setTicked(new Set()); }} />
          </>
        )}
        <span className="ml-auto text-xs tabular-nums text-muted-foreground">{shown.length === chunks.length ? `청크 ${chunks.length}개` : `청크 ${shown.length} / ${chunks.length}개`}</span>
      </div>
      {chunks.length === 0 && provenance && (
        <section className="rounded-lg border border-border bg-card p-4">
          <h3 className="mb-2 font-semibold">승인된 Run 결과</h3>
          <p className="text-sm text-muted-foreground">{String(provenance.run.scenario || "—")} · {String(provenance.run.status || "완료")} · 확인된 취약점 0개</p>
          {provenance.score && <dl className="mt-3 grid gap-2 text-sm sm:grid-cols-2">
            {Object.entries(provenance.score).map(([key, value]) => <div key={key}><dt className="text-muted-foreground">{key}</dt><dd className="m-0 font-mono">{String(value)}</dd></div>)}
          </dl>}
          {provenance.actions.length > 0 && <p className="mt-3 text-sm">기록된 액션 {provenance.actions.length}개</p>}
        </section>
      )}
      {shown.length === 0 ? <Message type="info">{chunks.length === 0 ? "검색에 넣을 확인된 취약점은 없습니다. Run 결과는 위에 보관됩니다." : "조건에 맞는 청크가 없습니다."}</Message> : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {shown.map((chunk, index) => {
            const enabled = isEnabled(chunk);
            const cwe = cweOf(chunk);
            return (
              <article key={chunk.id ?? index} className={cn("flex h-full min-h-[11.5rem] min-w-0 flex-col gap-3 rounded-lg border p-4 transition-colors", enabled ? "bg-card" : "bg-muted/30", chunk.id != null && ticked.has(chunk.id) ? "border-primary/50 ring-1 ring-primary/20" : "border-border")}>
                <div className="flex flex-wrap items-center gap-2">
                  {chunk.id != null && <Checkbox checked={ticked.has(chunk.id)} onChange={() => flip(chunk.id as number)}><span className="sr-only">청크 {index + 1} 선택</span></Checkbox>}
                  <span className="font-mono text-xs tabular-nums text-muted-foreground">#{index + 1}</span>
                  <SeverityBadge severity={chunk.severity} />
                  <VerificationBadge chunk={chunk} />
                  <span className="ml-auto"><Switch selected={enabled} appearance="toggle" disabled={busy || chunk.id == null} onClick={() => onToggle(chunk)}><span className="text-xs text-muted-foreground">{enabled ? "검색에 사용" : "검색에서 제외"}<span className="sr-only">: {chunk.title}</span></span></Switch></span>
                </div>
                <button type="button" onClick={() => onOpen(chunk)} className="flex flex-1 min-w-0 flex-col gap-1.5 rounded-md border-0 bg-transparent p-0 text-left shadow-none outline-none transition-colors hover:text-primary focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-4">
                  <h3 className="m-0 line-clamp-1 break-words text-sm font-medium leading-snug" title={ko(chunk.title) !== chunk.title ? chunk.title : undefined}>{ko(chunk.title)}</h3>
                  {evidenceOf(chunk).request && <code className="block truncate font-mono text-xs leading-normal text-muted-foreground" title={evidenceOf(chunk).request}>{evidenceOf(chunk).request}</code>}
                  {(ko(bodyOf(chunk)) || !evidenceOf(chunk).recorded) && <p className="m-0 line-clamp-2 whitespace-pre-line break-words text-sm leading-snug text-muted-foreground">{ko(bodyOf(chunk)) || "증거가 기록되지 않았습니다"}</p>}
                </button>
                <div className="mt-auto flex flex-wrap items-center gap-2 border-t border-border/60 pt-3">
                  <span className="font-mono text-xs text-muted-foreground" title={linkNames(linksOf(chunk))}>{linkLine(linksOf(chunk)) || "—"}</span>
                  <span className="ml-auto text-xs text-muted-foreground">{relTime(chunk.indexed_at)}</span>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
