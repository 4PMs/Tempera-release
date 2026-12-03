import { useEffect, useState } from "react";
import { api, type MemoryFinding, type MemoryInjection } from "@/api/client";
import { Field } from "@/components/ui/field";
import { Button, Message, Select, TextArea, WaitSpinner } from "@/components/ui/kit";
import { Segmented } from "@/components/ui/segmented";
import { useKorean } from "@/lib/koreanText";
import { SeverityBadge, bodyOf, evidenceOf } from "./shared";

const TOP_K = [3, 5, 10, 20];
const SOURCE_LABEL = { scenario: "시나리오로 만든 질의", operator: "하네스에 적어 둔 질의", default: "기본 질의 (이 환경의 확인된 취약점 항목)" } as const;

type Basis = "scenario" | "query";
type Row = MemoryFinding & { in_context?: boolean };
type Scenario = { id: string; title?: string; summary?: string };

/** One chunk the memory returned: where it ranks, how serious it is, what it says and how close it is. The same row serves both ways of asking. */
function ChunkRow({ item, index, ko, onOpen }: { item: Row; index: number; ko: (text: string) => string; onOpen: (chunk: MemoryFinding) => void }) {
  const request = evidenceOf(item).request;
  const left = item.in_context === false;
  return (
    <li>
      <button type="button" onClick={() => onOpen(item)} className="flex w-full items-center gap-3 border-0 bg-transparent px-4 py-2.5 text-left shadow-none outline-none transition-colors hover:bg-accent/50 focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-ring">
        <span className="w-5 shrink-0 text-right text-xs tabular-nums text-muted-foreground">{index + 1}</span>
        <SeverityBadge severity={item.severity} />
        <span className="min-w-0 flex-1">
          <span className={`block truncate text-sm ${left ? "text-muted-foreground" : ""}`} title={ko(item.title) !== item.title ? item.title : undefined}>{ko(item.title)}</span>
          <span className="block truncate font-mono text-xs text-muted-foreground">{request ?? (ko(bodyOf(item)) || "증거가 기록되지 않았습니다")}</span>
        </span>
        {item.duplicates ? <span className="shrink-0 text-xs tabular-nums text-muted-foreground" title={`같은 취약점 항목이 다른 Run ${item.duplicates}개에도 있어 하나로 합쳤습니다`}>{`같은 취약점 항목 +${item.duplicates}`}</span> : null}
        {left && <span className="shrink-0 text-xs text-muted-foreground">한도 초과</span>}
        <span className="w-10 shrink-0 text-right font-mono text-xs tabular-nums text-muted-foreground" title="질의와의 유사도">{Math.round((item.score ?? 0) * 100)}%</span>
      </button>
    </li>
  );
}

/** `6 → 4 → 2`: how many chunks were fetched, how many the filters left, how many fit in the context, as one bar. */
function Funnel({ plan }: { plan: MemoryInjection }) {
  const stage = (kind: string) => plan.stages.find((item) => item.kind === kind && item.status === "succeeded");
  const retrieval = stage("retrieval")?.output as { count?: number; below_min_score?: number } | undefined;
  const fetched = (retrieval?.count ?? 0) + (retrieval?.below_min_score ?? 0);
  const filtered = plan.findings.length;
  const included = plan.findings.filter((item) => item.in_context).length;
  const format = stage("format");
  const chars = (format?.output as { chars?: number } | undefined)?.chars;
  const instruction = stage("instruction");
  const folded = plan.findings.reduce((sum, item) => sum + (item.duplicates ?? 0), 0);
  if (fetched === 0) return null;
  const part = (count: number) => `${(count / fetched) * 100}%`;
  return (
    <div>
      <p className="m-0 font-mono text-sm tabular-nums">{`${fetched} → ${filtered} → ${included}`}<span className="ml-3 font-sans text-xs text-muted-foreground">가져옴 → 필터 후 → 컨텍스트에 포함</span></p>
      <div className="mt-2 flex h-1.5 w-full overflow-hidden rounded-full bg-muted" role="img" aria-label={`가져옴 ${fetched}, 필터 후 ${filtered}, 컨텍스트에 포함 ${included}`}>
        <span className="h-full bg-primary" style={{ width: part(included) }} />
        <span className="h-full bg-muted-foreground/40" style={{ width: part(filtered - included) }} />
      </div>
      <p className="m-0 mt-1.5 font-mono text-xs text-muted-foreground">{[folded > 0 && `같은 취약점 항목 ${folded}개를 합침`, chars != null && `형식 ${chars}자${plan.max_chars ? ` / 한도 ${plan.max_chars}자` : ""}`, instruction && `지시문 ${(instruction.output as { position?: string }).position === "after" ? "뒤" : "앞"} ${(instruction.output as { chars?: number }).chars ?? 0}자`].filter(Boolean).join(" · ")}</p>
    </div>
  );
}

/**
 * Trying the memory. Asking about a scenario is exactly what a Run starting now is given: the harness in use, its query, and the text the agent receives. Asking
 * a question of one's own searches the chunks and ranks them.
 */
export function RetrievalTest({ environments, initial, onOpen }: { environments: string[]; initial: string; onOpen: (chunk: MemoryFinding) => void }) {
  const [environment, setEnvironment] = useState(environments.includes(initial) ? initial : environments[0] ?? "");
  const [basis, setBasis] = useState<Basis>("scenario");
  const [scenario, setScenario] = useState("");
  const [scenarios, setScenarios] = useState<Scenario[]>([]);
  const [query, setQuery] = useState("");
  const [topK, setTopK] = useState(5);
  const [plan, setPlan] = useState<MemoryInjection | null>(null);
  const [found, setFound] = useState<Row[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { let live = true; (api.getScenarios() as Promise<Scenario[]>).then((items) => { if (live) setScenarios(items); }).catch(() => undefined); return () => { live = false; }; }, []);
  const rows: Row[] = basis === "scenario" ? plan?.findings ?? [] : found ?? [];
  const ko = useKorean(rows.map((item) => item.title));

  const ready = Boolean(environment) && (basis === "scenario" || query.trim() !== "");
  const run = async () => {
    if (!ready || loading) return;
    setLoading(true); setError("");
    try {
      if (basis === "scenario") { setPlan(await api.getMemoryInjection(environment, scenario || undefined)); setFound(null); }
      else { setFound((await api.getMemoryContext(environment, query.trim(), topK)).findings); setPlan(null); }
    } catch (failure) { setError(failure instanceof Error ? failure.message : "검색에 실패했습니다."); }
    finally { setLoading(false); }
  };

  const shown = basis === "scenario" ? plan !== null : found !== null;
  return (
    <div className="grid items-start gap-4" style={{ gridTemplateColumns: "minmax(20rem, 26rem) minmax(0, 1fr)" }}>
      <section className="flex flex-col gap-4 rounded-lg border border-border bg-card p-4">
        <Field label="환경">
          <Select value={environment} onChange={(_event: unknown, change: { value?: string | number | boolean }) => setEnvironment(String(change.value))}>
            {environments.map((name) => <Select.Option key={name} value={name} label={name} />)}
          </Select>
        </Field>
        <Field label="기준">
          <Segmented<Basis> size="sm" label="기준" value={basis} onChange={setBasis} options={[{ value: "scenario", label: "시나리오" }, { value: "query", label: "직접 질의" }]} />
        </Field>
        <Field label="시작할 시나리오">
          <Select disabled={basis !== "scenario"} value={scenario} onChange={(_event: unknown, change: { value?: string | number | boolean }) => setScenario(String(change.value ?? ""))}>
            <Select.Option value="" label="시나리오 없음" />
            {scenarios.map((item) => <Select.Option key={item.id} value={item.id} label={`${item.id} · ${item.title || item.summary || ""}`.slice(0, 80)} />)}
          </Select>
        </Field>
        <Field label="질의">
          <TextArea rowsMin={4} disabled={basis !== "query"} value={query} placeholder="예: 로그인 폼의 SQL 인젝션" onChange={(_event: unknown, change: { value: string }) => setQuery(change.value)} />
        </Field>
        <Field label="반환 개수 (Top K)">
          <Select disabled={basis !== "query"} value={String(topK)} onChange={(_event: unknown, change: { value?: string | number | boolean }) => setTopK(Number(change.value))}>
            {TOP_K.map((n) => <Select.Option key={n} value={String(n)} label={String(n)} />)}
          </Select>
        </Field>
        <Button appearance="primary" label="실행" disabled={!ready || loading} onClick={() => void run()} />
      </section>

      <section className="flex min-w-0 flex-col gap-5">
        {loading ? <WaitSpinner size="large" />
          : error ? <Message type="error">{error}</Message>
          : !shown ? <Message type="info">{basis === "scenario" ? "시나리오를 고르고 실행하면 Run을 시작할 때 에이전트가 받는 컨텍스트이 여기에 표시됩니다." : "질의를 입력하고 실행하면 가까운 청크가 여기에 표시됩니다."}</Message>
          : (
            <>
              {plan && basis === "scenario" && (
                <>
                  <div>
                    <p className="m-0 text-sm"><span className="text-muted-foreground">하네스 </span>{plan.harness_version ? `v${plan.harness_version}` : "기본값"}<span className="mx-2 text-muted-foreground">·</span><span className="text-muted-foreground">질의 </span>{SOURCE_LABEL[plan.query_source]}</p>
                    <details className="mt-1 text-xs text-muted-foreground"><summary className="cursor-pointer select-none">사용한 질의</summary><p className="m-0 mt-1.5 break-words font-mono">{plan.query}</p></details>
                  </div>
                  <Funnel plan={plan} />
                </>
              )}
              {basis === "query" && <p className="m-0 text-sm text-muted-foreground">{`${rows.length}개 청크 · 유사도 순`}</p>}
              {rows.length === 0
                ? <p className="m-0 text-sm text-muted-foreground">일치하는 청크가 없습니다. 사용 중인 청크가 있는지 확인하세요.</p>
                : <ul className="m-0 list-none divide-y divide-border overflow-hidden rounded-lg border border-border bg-card p-0">{rows.map((item, index) => <ChunkRow key={item.id ?? index} item={item} index={index} ko={ko} onOpen={onOpen} />)}</ul>}
              {plan && basis === "scenario" && (
                <section>
                  <h3 className="m-0 mb-2 text-xs font-normal text-muted-foreground">에이전트가 받는 컨텍스트 (원문)</h3>
                  {plan.prompt
                    ? <pre className="m-0 max-h-[28rem] overflow-auto whitespace-pre-wrap break-words rounded-lg border border-border bg-card p-4 font-mono text-xs leading-5">{plan.prompt}</pre>
                    : <p className="m-0 text-sm text-muted-foreground">주입할 컨텍스트이 없습니다. 이 Run은 이전 기록 없이 시작합니다.</p>}
                </section>
              )}
            </>
          )}
      </section>
    </div>
  );
}
