import { useState } from "react";
import type { MemoryHarnessRun } from "@/api/client";
import { Button, Message, TabBar, Text, WaitSpinner } from "@/components/ui/kit";
import { SeverityBadge } from "../knowledge/shared";
import { stageLine } from "./model.ts";

type View = "prompt" | "chunks";
const words = (text: string) => text.trim().split(/\s+/).filter(Boolean).length;

/**
 * A test run, as Langfuse's playground has it: type a query (or leave it for the retrieval's own), run the draft, and read what each step did and
 * the prompt that came out. The draft is run as it stands, saved or not, so a change can be tried before it reaches a Run.
 */
export function TestPanel({ run, running, error, blocked, onRun }: { run: MemoryHarnessRun | null; running: boolean; error: string; blocked: string; onRun: (query: string) => void }) {
  const [query, setQuery] = useState("");
  const [view, setView] = useState<View>("prompt");
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
      <div className="flex items-center gap-2">
        <Text value={query} onChange={(_event: unknown, change: { value: string }) => setQuery(change.value)} placeholder="시험 질의" aria-label="시험 질의" style={{ flex: 1 }}
          onKeyDown={(event: React.KeyboardEvent) => { if (event.key === "Enter" && !running && !blocked) onRun(query); }} />
        <Button appearance="primary" label="시험 실행" disabled={running || Boolean(blocked)} onClick={() => onRun(query)} />
      </div>
      </div>
      {blocked && <Message type="warning">{blocked}</Message>}
      {error && <Message type="error">{error}</Message>}
      {running ? <WaitSpinner size="large" />
        : !run ? null
        : (
          <>
            <div className="flex flex-col gap-1 text-sm">
              <p className="m-0 truncate text-muted-foreground" title={run.query}>질의 <span className="text-foreground">{run.query}</span></p>
              <p className="m-0 flex flex-wrap gap-x-4 text-muted-foreground">
                <span>청크 <span className="tabular-nums text-foreground">{run.findings.length}</span></span>
                <span>컨텍스트 <span className="tabular-nums text-foreground">{words(run.context)}단어</span></span>
                <span>프롬프트 <span className="tabular-nums text-foreground">{words(run.prompt)}단어</span></span>
                {run.config_version != null && <span>버전 <span className="tabular-nums text-foreground">v{run.config_version}</span></span>}
              </p>
            </div>
            <ol className="m-0 list-none divide-y divide-border overflow-hidden rounded-lg border border-border p-0">
              {run.stages.map((stage, index) => (
                <li key={stage.id} className="flex items-baseline gap-3 px-3 py-2 text-sm" style={{ opacity: stage.status === "skipped" ? 0.6 : 1 }}>
                  <span className="w-5 shrink-0 text-xs tabular-nums text-muted-foreground">{index + 1}</span>
                  <span className="min-w-0 flex-1 truncate">{stage.name ?? stage.id}</span>
                  <span className="shrink-0 tabular-nums text-muted-foreground">{stageLine(stage)}</span>
                </li>
              ))}
            </ol>
            <TabBar activeTabId={view} onChange={(_event: unknown, change: { selectedTabId?: string }) => setView(String(change.selectedTabId) as View)}>
              <TabBar.Tab tabId="prompt" label="프롬프트" />
              <TabBar.Tab tabId="chunks" label={`청크 ${run.findings.length}`} />
            </TabBar>
            {view === "prompt" && (run.prompt
              ? <pre className="m-0 max-h-[28rem] overflow-auto whitespace-pre-wrap break-words rounded-lg border border-border bg-muted p-3 font-mono text-xs leading-relaxed">{run.prompt}</pre>
              : <Message type="info">프롬프트 없음</Message>)}
            {view === "chunks" && (run.findings.length === 0 ? <Message type="info">남은 청크가 없습니다.</Message> : (
              <ul className="m-0 list-none divide-y divide-border overflow-hidden rounded-lg border border-border p-0">
                {run.findings.map((chunk, index) => (
                  <li key={chunk.id ?? index} className="flex items-center gap-3 px-3 py-2 text-sm">
                    <span className="w-5 shrink-0 text-xs tabular-nums text-muted-foreground">{index + 1}</span>
                    <SeverityBadge severity={chunk.severity} />
                    <span className="min-w-0 flex-1 truncate">{chunk.title}</span>
                    <span className="shrink-0 font-mono text-xs text-muted-foreground">{chunk.cwe_id}</span>
                    {chunk.score != null && <span className="shrink-0 text-xs tabular-nums text-muted-foreground">{Math.round(chunk.score * 100)}%</span>}
                  </li>
                ))}
              </ul>
            ))}
          </>
        )}
    </div>
  );
}
