/**
 * 인덱스 — the Run memory the agent retrieves from, laid out as RAGFlow and Dify lay out a knowledge base: documents (one per indexed Run output),
 * the chunks inside a document, and a retrieval test to see what a question would bring back.
 */
import { confirm } from "@/components/ui/confirm";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, type MemoryCandidate, type MemoryDocument, type MemoryEnvStat, type MemoryFinding } from "@/api/client";
import { toast } from "@/components/ui/sonner";
import { Button, Message, Search, Select, TabBar, WaitSpinner } from "@/components/ui/kit";
import { ApprovalSheet } from "./knowledge/ApprovalSheet";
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
  const [pending, setPending] = useState<MemoryCandidate[]>([]);
  const [declined, setDeclined] = useState<MemoryCandidate[]>([]);
  const [approving, setApproving] = useState(false);
  const [error, setError] = useState("");
  const loadSequence = useRef(0);
  const names = useMemo(() => envs.map((env) => env.environment), [envs]);
  const namesKey = names.join(",");

  const load = useCallback(async () => {
    const sequence = ++loadSequence.current;
    if (names.length === 0) { setDocuments([]); setChunks([]); setPending([]); setDeclined([]); setLoading(false); return; }
    setLoading(true);
    setDocuments([]); setChunks([]); setPending([]); setDeclined([]);
    try {
      const [docs, found, candidates] = await Promise.all([
        Promise.all(names.map((name) => api.getMemoryDocuments(name, 500).then((r) => r.documents).catch(() => [] as MemoryDocument[]))),
        Promise.all(names.map((name) => api.getMemoryFindings(name, 2000).then((r) => r.findings).catch(() => [] as MemoryFinding[]))),
        Promise.all(names.map((name) => api.getMemoryCandidates(name).catch(() => ({ pending: [] as MemoryCandidate[], declined: [] as MemoryCandidate[] })))),
      ]);
      if (sequence !== loadSequence.current) return;
      setDocuments(docs.flat()); setChunks(found.flat());
      setPending(candidates.flatMap((item) => item.pending)); setDeclined(candidates.flatMap((item) => item.declined));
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

  // 갱신 looks for finished Runs that are not in the memory yet; nothing is added until they are approved in the sheet it opens.
  const update = () => guard(async () => {
    // Documents indexed before their CWE, OWASP and ATT&CK were carried over are indexed again first, keeping which chunks are switched off.
    const repaired = (await Promise.all(names.map((name) => api.repairMemory(name).catch(() => ({ repaired: 0 }))))).reduce((sum, item) => sum + item.repaired, 0);
    await load(); onRefresh();
    if (repaired > 0) toast.success(`문서 ${repaired}개의 CWE·OWASP·ATT&CK 정보를 보정했습니다.`);
    setApproving(true);
  });
  const approve = (runIds: string[]) => guard(async () => {
    let added = 0;
    for (const runId of runIds) added += (await api.indexMemoryRun(runId)).indexed;
    await load(); onRefresh();
    toast.success(`Run ${runIds.length}개를 승인했습니다. 청크 ${added}개가 추가됐습니다.`);
  });
  const decline = (runIds: string[]) => guard(async () => {
    for (const runId of runIds) await api.declineMemoryRun(runId);
    await load();
    toast.success(`Run ${runIds.length}개를 제외했습니다.`);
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
                {stat("청크", totals.chunks)}{stat("사용 중", totals.enabled)}{stat("마지막 인덱싱", totals.last ? relTime(totals.last) : "—")}
              </span>
              <Button appearance={pending.length > 0 ? "primary" : "secondary"} label={pending.length > 0 ? `갱신 ${pending.length}` : "갱신"} title={pending.length > 0 ? `승인을 기다리는 Run ${pending.length}개` : "새로 끝난 Run 확인"} disabled={loading || busy || names.length === 0} onClick={() => void update()} />
            </div>
          </div>
          {error && <Message type="error">{error}</Message>}
          {loading && documents.length === 0 ? <WaitSpinner size="large" />
            : shown.length === 0 ? (
              <Message type="info">
                {documents.length === 0 ? "승인한 Run이 아직 없습니다. 갱신에서 끝난 Run을 확인하고 승인하면 여기에 나타납니다." : "조건에 맞는 문서가 없습니다."}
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

      {approving && (
        <ApprovalSheet
          pending={pending} declined={declined} busy={busy}
          onApprove={(ids) => { void approve(ids).then(() => { if (ids.length >= pending.length) setApproving(false); }); }}
          onDecline={(ids) => { void decline(ids).then(() => { if (ids.length >= pending.length) setApproving(false); }); }}
          onClose={() => setApproving(false)}
        />
      )}

      {openChunk && (
        <ChunkSheet
          chunk={openChunk} busy={busy} onClose={() => setOpenChunk(null)}
          onToggle={() => void setEnabled([openChunk], !isEnabled(openChunk))} onDelete={() => removeChunks([openChunk])}
        />
      )}
    </div>
  );
}
