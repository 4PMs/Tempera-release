/**
 * 인덱스 — the Run memory the agent retrieves from, laid out as RAGFlow and Dify lay out a knowledge base: documents (one per indexed Run output),
 * the chunks inside a document, and a retrieval test to see what a question would bring back.
 */
import { confirm } from "@/components/ui/confirm";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, type MemoryDocument, type MemoryEnvStat, type MemoryFinding } from "@/api/client";
import { toast } from "@/components/ui/sonner";
import { Button, Message, Search, Select, TabBar, WaitSpinner } from "@/components/ui/kit";
import { ChunkSheet } from "./knowledge/ChunkSheet";
import { ChunkView } from "./knowledge/ChunkView";
import { DocumentsTable } from "./knowledge/DocumentsTable";
import { RetrievalTest } from "./knowledge/RetrievalTest";
import { isEnabled, relTime, severityRank } from "./knowledge/shared";

type Tab = "documents" | "retrieval";

export function MemoryKnowledgePage({ envs, onRefresh }: { envs: MemoryEnvStat[]; onRefresh: () => void }) {
  const [tab, setTab] = useState<Tab>("documents");
  const [documents, setDocuments] = useState<MemoryDocument[]>([]);
  const [chunks, setChunks] = useState<MemoryFinding[]>([]);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [query, setQuery] = useState("");
  const [envFilter, setEnvFilter] = useState("all");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [openDocument, setOpenDocument] = useState<string | null>(null);
  const [openChunk, setOpenChunk] = useState<MemoryFinding | null>(null);
  const [error, setError] = useState("");
  const loadSequence = useRef(0);
  const [embedding, setEmbedding] = useState<{ enabled: boolean; local: boolean; embedded: number; total: number } | null>(null);
  const names = useMemo(() => envs.map((env) => env.environment), [envs]);
  const namesKey = names.join(",");

  const load = useCallback(async () => {
    const sequence = ++loadSequence.current;
    if (names.length === 0) { setDocuments([]); setChunks([]); setLoading(false); return; }
    setLoading(true);
    setDocuments([]); setChunks([]);
    try {
      void Promise.all(names.map((name) => api.getMemoryEmbedding(name).catch(() => null))).then((all) => {
        if (sequence !== loadSequence.current) return;
        const known = all.filter((item) => item !== null);
        setEmbedding(known.length === 0 ? null : { enabled: known[0].enabled, local: known[0].local, embedded: known.reduce((n, i) => n + i.embedded, 0), total: known.reduce((n, i) => n + i.total, 0) });
      });
      const [docs, found] = await Promise.all([
        Promise.all(names.map((name) => api.getMemoryDocuments(name, 500).then((r) => r.documents).catch(() => [] as MemoryDocument[]))),
        Promise.all(names.map((name) => api.getMemoryFindings(name, 2000).then((r) => r.findings).catch(() => [] as MemoryFinding[]))),
      ]);
      if (sequence !== loadSequence.current) return;
      setDocuments(docs.flat()); setChunks(found.flat());
    } finally { if (sequence === loadSequence.current) setLoading(false); }
    // names is read through its joined key so a new array with the same environments does not reload
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [namesKey]);
  useEffect(() => { void load(); }, [load]);

  const worst = useMemo(() => {
    const out = new Map<string, string>();
    for (const chunk of chunks) {
      const current = out.get(chunk.run_id);
      if (!current || severityRank(chunk.severity) < severityRank(current)) out.set(chunk.run_id, chunk.severity ?? "info");
    }
    return out;
  }, [chunks]);

  const shown = useMemo(() => {
    const term = query.trim().toLowerCase();
    return documents.filter((doc) => (envFilter === "all" || doc.environment === envFilter)
      && (!term || [doc.name, doc.document_id, doc.environment].some((value) => value?.toLowerCase().includes(term))));
  }, [documents, query, envFilter]);

  const totals = useMemo(() => ({
    documents: documents.length,
    chunks: documents.reduce((sum, doc) => sum + doc.chunk_count, 0),
    enabled: documents.reduce((sum, doc) => sum + doc.enabled_chunks, 0),
    last: documents.map((doc) => doc.indexed_at ?? "").sort().at(-1) ?? null,
  }), [documents]);

  const guard = async (work: () => Promise<void>) => {
    setBusy(true); setError("");
    try { await work(); } catch (failure) { setError(failure instanceof Error ? failure.message : "작업에 실패했습니다."); } finally { setBusy(false); }
  };

  // What the agents record while they work reaches the memory on its own; 갱신 only reads it again.
  const update = () => guard(async () => {
    await Promise.all(names.map((name) => api.repairMemory(name).catch(() => ({ repaired: 0 }))));
    await load(); onRefresh();
  });
  const reindex = (doc: MemoryDocument) => guard(async () => { await api.indexMemoryRun(doc.document_id, true); await load(); onRefresh(); });
  const removeDocuments = async (ids: string[]) => {
    if (!(await confirm({ title: `문서 ${ids.length}개와 그 청크를 삭제할까요?`, description: "Run 자체는 남고 다시 인덱싱할 수 있습니다.", destructive: true }))) return;
    void guard(async () => {
      await Promise.all(ids.map((id) => api.deleteMemoryRun(id)));
      setSelected(new Set()); if (openDocument && ids.includes(openDocument)) setOpenDocument(null);
      await load(); onRefresh();
    });
  };

  const patchChunks = (ids: Set<number>, enabled: boolean) => {
    setChunks((current) => current.map((chunk) => (chunk.id != null && ids.has(chunk.id) ? { ...chunk, enabled } : chunk)));
    setOpenChunk((current) => (current && current.id != null && ids.has(current.id) ? { ...current, enabled } : current));
  };
  const setEnabled = (list: MemoryFinding[], enabled: boolean) => guard(async () => {
    const ids = new Set(list.flatMap((chunk) => (chunk.id == null ? [] : [chunk.id])));
    await Promise.all([...ids].map((id) => api.setMemoryChunkEnabled(id, enabled)));
    patchChunks(ids, enabled); await load();
  });
  const removeChunks = async (list: MemoryFinding[]) => {
    if (!(await confirm({ title: `청크 ${list.length}개를 삭제할까요?`, description: "원본 Run을 다시 인덱싱하면 복원됩니다.", destructive: true }))) return;
    void guard(async () => {
      await Promise.all(list.flatMap((chunk) => (chunk.id == null ? [] : [api.deleteMemoryChunk(chunk.id)])));
      setOpenChunk(null); await load(); onRefresh();
    });
  };

  const current = openDocument ? documents.find((doc) => doc.document_id === openDocument) : undefined;
  const stat = (label: string, value: string | number) => (<span key={label} className="whitespace-nowrap"><span className="text-muted-foreground">{label} </span><span className="font-medium tabular-nums">{value}</span></span>);

  return (
    <div className="flex flex-col gap-4">
      <TabBar activeTabId={tab} onChange={(_event: unknown, change: { selectedTabId?: string }) => setTab(String(change.selectedTabId) as Tab)}>
        <TabBar.Tab tabId="documents" label={`문서 ${totals.documents}`} />
        <TabBar.Tab tabId="retrieval" label="검색 테스트" />
      </TabBar>

      {tab === "documents" && !current && (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <Search inline value={query} onChange={(_event: unknown, change: { value: string }) => setQuery(change.value)} placeholder="문서 검색" style={{ width: 260, flex: "none" }} />
            {names.length > 1 && (
              <Select inline value={envFilter} onChange={(_event: unknown, change: { value?: string | number | boolean }) => setEnvFilter(String(change.value))} style={{ width: 180, flex: "none" }}>
                <Select.Option value="all" label="모든 환경" />
                {names.map((name) => <Select.Option key={name} value={name} label={name} />)}
              </Select>
            )}
            {selected.size > 0 && (
              <>
                <span className="opacity-70">{selected.size}개 선택</span>
                <Button appearance="destructive" label="삭제" disabled={busy} onClick={() => removeDocuments([...selected])} />
              </>
            )}
            <div className="ml-auto flex flex-wrap items-center gap-4">
              <span className="flex flex-wrap gap-x-4 gap-y-1 text-xs">
                {stat("청크", totals.chunks)}{stat("사용 중", totals.enabled)}{stat("마지막 인덱싱", totals.last ? relTime(totals.last) : "—")}{embedding && stat("의미 검색", embedding.enabled ? `${embedding.local ? "이 서버" : "외부 서비스"} · ${embedding.embedded}/${embedding.total}` : "꺼짐")}
              </span>
              <Button appearance="secondary" label="갱신" title="에이전트가 새로 기록한 내용 불러오기" disabled={loading || busy || names.length === 0} onClick={() => void update()} />
            </div>
          </div>
          {error && <Message type="error">{error}</Message>}
          {loading && documents.length === 0 ? <WaitSpinner size="large" />
            : shown.length === 0 ? (
              <Message type="info">
                {documents.length === 0 ? "아직 기록된 내용이 없습니다. 에이전트가 환경을 점검하면서 확인한 내용이 여기에 자동으로 쌓입니다." : "조건에 맞는 문서가 없습니다."}
              </Message>
            ) : (
              <DocumentsTable
                documents={shown} worst={worst} showEnvironment={names.length > 1} selected={selected} busy={busy}
                onSelect={(id) => setSelected((prev) => { const next = new Set(prev); if (next.has(id)) next.delete(id); else next.add(id); return next; })}
                onSelectAll={() => setSelected((prev) => (shown.every((doc) => prev.has(doc.document_id)) ? new Set() : new Set(shown.map((doc) => doc.document_id))))}
                onOpen={(doc) => setOpenDocument(doc.document_id)} onReindex={(doc) => void reindex(doc)} onDelete={(doc) => removeDocuments([doc.document_id])}
              />
            )}
        </>
      )}

      {tab === "documents" && current && (
        <ChunkView
          document={current} chunks={chunks.filter((chunk) => chunk.run_id === current.document_id)} busy={busy}
          onBack={() => setOpenDocument(null)} onOpen={setOpenChunk}
          onToggle={(chunk) => void setEnabled([chunk], !isEnabled(chunk))} onBulk={(list, enabled) => void setEnabled(list, enabled)} onDelete={removeChunks}
        />
      )}

      {tab === "retrieval" && <RetrievalTest environments={names} initial={envFilter} onOpen={setOpenChunk} />}

      {openChunk && (
        <ChunkSheet
          chunk={openChunk} busy={busy} onClose={() => setOpenChunk(null)}
          onToggle={() => void setEnabled([openChunk], !isEnabled(openChunk))} onDelete={() => removeChunks([openChunk])}
        />
      )}
    </div>
  );
}
