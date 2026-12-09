import { useEffect, useState } from "react";
import { api, type MemoryFinding, type MemoryGiven } from "@/api/client";
import { Sheet } from "@/components/ui/sheet";
import { Button, Switch, TabBar } from "@/components/ui/kit";
import { useKorean } from "@/lib/koreanText";
import { SeverityBadge, VerificationBadge, absTime, relTime, bodyOf, contextOf, evidenceOf, isEnabled, linksOf } from "./shared";

type View = "body" | "fields" | "context" | "received";

const SOURCE = { scenario: "시나리오로 만든 질의", operator: "지시 내용으로 찾음", default: "기본 질의" } as const;

/** The jobs whose Runs were handed this chunk. */
function Received({ chunk }: { chunk: MemoryFinding }) {
  const [given, setGiven] = useState<MemoryGiven[] | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    if (chunk.id == null) { setGiven([]); return; }
    api.getMemoryChunkReceived(chunk.environment, chunk.id).then((data) => { if (live) setGiven(data.injections); }).catch(() => { if (live) setFailed(true); });
    return () => { live = false; };
  }, [chunk.id, chunk.environment]);
  if (failed) return <p className="m-0 text-sm text-muted-foreground">기록을 불러오지 못했습니다.</p>;
  if (given === null) return <p className="m-0 text-sm text-muted-foreground">불러오는 중</p>;
  if (given.length === 0) return <p className="m-0 text-sm text-muted-foreground">이 청크를 받은 Run이 아직 없습니다.</p>;
  const runs = given.reduce((sum, item) => sum + item.run_ids.length, 0);
  return (
    <div className="flex flex-col gap-4">
      <p className="m-0 text-sm">{`${given.length}번 시작에서 Run ${runs}개가 받았습니다`}</p>
      <ul className="m-0 list-none divide-y divide-border overflow-hidden rounded-lg border border-border bg-card p-0">
        {given.map((item) => (
          <li key={item.job_id} className="px-3 py-2.5">
            <p className="m-0 flex flex-wrap items-baseline gap-x-3 text-sm"><span>{item.scenario ?? "시나리오 없음"}</span><span className="text-xs text-muted-foreground">{SOURCE[item.query_source]}</span><span className="ml-auto text-xs tabular-nums text-muted-foreground" title={absTime(item.created_at)}>{relTime(item.created_at)}</span></p>
            <p className="m-0 mt-1 break-all font-mono text-xs text-muted-foreground">{item.run_ids.length ? item.run_ids.join(" · ") : item.job_id}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** One chunk opened: the evidence as indexed, the fields it was split into, and what the agent would read. */
export function ChunkSheet({ chunk, onClose, onToggle, onDelete, busy }: { chunk: MemoryFinding; onClose: () => void; onToggle: () => void; onDelete: () => void; busy: boolean }) {
  const [view, setView] = useState<View>("body");
  const body = bodyOf(chunk);
  const links = linksOf(chunk);
  const evidence = evidenceOf(chunk);
  const ko = useKorean([chunk.title, body, evidence.observation]);
  const fields: Array<[string, string]> = [
    ["제목", ko(chunk.title)],
    ["CWE", links.cwe ? [links.cwe.id, links.cwe.name].filter(Boolean).join(" ") : "—"],
    ["OWASP", links.owasp ? [links.owasp.code, links.owasp.name].filter(Boolean).join(" ") : "—"],
    ["ATT&CK", links.attack.length ? links.attack.map((item) => [item.id, item.name].filter(Boolean).join(" ")).join("\n") : "—"],
    ["환경", chunk.environment],
    ["시나리오", chunk.scenario ?? "—"],
    ["Run", chunk.run_id ?? "—"],
    ["인덱싱", absTime(chunk.indexed_at)],
  ];
  const enabled = isEnabled(chunk);
  return (
    <Sheet open onClose={onClose} title={ko(chunk.title)} bodyClassName="flex flex-col gap-6">
      <div className="flex flex-wrap items-center gap-3">
        <SeverityBadge severity={chunk.severity} />
        <VerificationBadge chunk={chunk} />
        <span className="ml-auto"><Switch selected={enabled} appearance="toggle" disabled={busy || chunk.id == null} onClick={onToggle}>{enabled ? "검색에 사용" : "검색에서 제외"}</Switch></span>
      </div>
      <dl className="m-0 space-y-2 border-l-2 border-border pl-3 text-xs">
        <div className="flex flex-wrap gap-x-3 gap-y-1"><dt className="text-muted-foreground">원본 Run</dt><dd className="m-0 min-w-0 break-all font-mono">{chunk.run_id || "—"}</dd></div>
        <div className="flex flex-wrap gap-x-3 gap-y-1"><dt className="text-muted-foreground">인덱싱</dt><dd className="m-0 tabular-nums text-muted-foreground">{absTime(chunk.indexed_at)}</dd></div>
      </dl>
      <TabBar activeTabId={view} onChange={(_event: unknown, change: { selectedTabId?: string }) => setView(String(change.selectedTabId) as View)}>
        <TabBar.Tab tabId="body" label="증거" />
        <TabBar.Tab tabId="fields" label="속성" />
        <TabBar.Tab tabId="context" label="주입 미리보기" />
        <TabBar.Tab tabId="received" label="받은 Run" />
      </TabBar>
      {view === "body" && (
        <div className="flex flex-col gap-5">
          {!evidence.recorded && !body && <p className="m-0 text-sm text-muted-foreground">이 청크에는 증거가 기록되지 않았습니다. 갱신하면 원본 Run에서 다시 읽어 채웁니다.</p>}
          {chunk.source && (
            <section>
              <h3 className="m-0 mb-1.5 text-xs font-normal text-muted-foreground">출처</h3>
              <dl className="m-0 space-y-1.5 rounded-lg border border-border bg-card px-3 py-2.5 text-xs">
                {chunk.source.step && <div className="flex gap-3"><dt className="w-14 shrink-0 text-muted-foreground">이유</dt><dd className="m-0 min-w-0 break-words">{chunk.source.step}</dd></div>}
                {chunk.source.request && <div className="flex gap-3"><dt className="w-14 shrink-0 text-muted-foreground">요청</dt><dd className="m-0 min-w-0 break-all font-mono">{chunk.source.request}</dd></div>}
                {chunk.source.evidence.length > 0 && <div className="flex gap-3"><dt className="w-14 shrink-0 text-muted-foreground">증거</dt><dd className="m-0 min-w-0 space-y-0.5">{chunk.source.evidence.map((item) => <span key={item.sha256} className="block break-all font-mono" title={item.sha256}>{item.sha256.slice(0, 16)}… <span className="font-sans text-muted-foreground">{item.role}</span></span>)}</dd></div>}
                <div className="flex gap-3"><dt className="w-14 shrink-0 text-muted-foreground">Run</dt><dd className="m-0 min-w-0 break-all font-mono">{chunk.run_id}</dd></div>
              </dl>
            </section>
          )}
          {evidence.request && <section><h3 className="m-0 mb-1.5 text-xs font-normal text-muted-foreground">확인한 요청</h3><code className="block break-all rounded-lg border border-border bg-card px-3 py-2 font-mono text-xs">{evidence.request}</code></section>}
          {evidence.route.length > 1 && (
            <section>
              <h3 className="m-0 mb-1.5 text-xs font-normal text-muted-foreground">거쳐 온 경로</h3>
              <ol className="m-0 list-none space-y-1 p-0">{evidence.route.map((step, index) => <li key={`${index}-${step}`} className="flex items-baseline gap-3"><span className="w-4 shrink-0 text-right text-xs tabular-nums text-muted-foreground">{index + 1}</span><code className="min-w-0 break-all font-mono text-xs">{step}</code></li>)}</ol>
            </section>
          )}
          {evidence.techniques.length > 0 && <section><h3 className="m-0 mb-1.5 text-xs font-normal text-muted-foreground">사용한 기법</h3><ul className="m-0 list-none space-y-1 p-0 text-sm">{evidence.techniques.map((item) => <li key={item}>{item}</li>)}</ul></section>}
          {evidence.observation && <section><h3 className="m-0 mb-1.5 text-xs font-normal text-muted-foreground">평가 결론</h3><p className="m-0 text-sm leading-7">{ko(evidence.observation)}</p></section>}
          {body && <section><h3 className="m-0 mb-1.5 text-xs font-normal text-muted-foreground">설명</h3><p className="m-0 whitespace-pre-wrap break-words text-sm leading-7">{ko(body)}</p>{ko(body) !== body && <details className="mt-2 text-xs text-muted-foreground"><summary className="cursor-pointer select-none">원문 보기</summary><pre className="m-0 mt-2 whitespace-pre-wrap break-words font-mono">{body}</pre></details>}</section>}
        </div>
      )}
      {view === "fields" && (
        <dl className="m-0 grid grid-cols-[6rem_minmax(0,1fr)] gap-x-3 gap-y-2 text-sm">
          {fields.map(([name, value]) => (<div key={name} className="contents"><dt className="text-muted-foreground">{name}</dt><dd className="m-0 whitespace-pre-line break-words">{value}</dd></div>))}
        </dl>
      )}
      {view === "received" && <Received chunk={chunk} />}
      {view === "context" && <p className="m-0 -mb-3 text-xs text-muted-foreground">에이전트에게 전달되는 원문 그대로입니다. 번역하지 않습니다.</p>}
      {view === "context" && <pre className="m-0 whitespace-pre-wrap break-words rounded-lg border border-border bg-card p-4 font-mono text-xs leading-6">{contextOf(chunk)}</pre>}
      <footer className="mt-auto flex items-center justify-between gap-4 border-t border-border pt-4">
        <span className="text-xs text-muted-foreground">원본 Run은 유지됩니다</span>
        <Button appearance="subtle" label="청크 삭제" disabled={busy || chunk.id == null} className="shrink-0 text-muted-foreground hover:text-destructive" onClick={onDelete} />
      </footer>
    </Sheet>
  );
}
