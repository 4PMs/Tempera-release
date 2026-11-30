/**
 * 평가 — does the harness give the agent the findings it should? Test cases (a search phrase and the rules its result must satisfy) are run
 * through a chosen harness; every run is kept, so a change to the harness can be judged by what it did to the pass rate and to each case.
 * Laid out as promptfoo lays out its results, with Langfuse's list of past runs and Ragas' retrieval scores.
 */
import { confirm } from "@/components/ui/confirm";
import { useCallback, useEffect, useMemo, useState } from "react";
import { api, type EvalCase, type EvalRun, type EvalRunInfo, type MemoryEnvStat, type MemoryHarnessState } from "@/api/client";
import { Button, Message, Select, TabBar, WaitSpinner } from "@/components/ui/kit";
import { CaseSheet } from "./evaluation/CaseSheet";
import { CasesPanel } from "./evaluation/CasesPanel";
import { HistoryPanel } from "./evaluation/HistoryPanel";
import { RunDetail } from "./evaluation/RunDetail";

type Tab = "history" | "cases";
const message = (failure: unknown, fallback: string) => (failure instanceof Error ? failure.message : fallback);

export function MemoryEvaluationPage({ envs }: { envs: MemoryEnvStat[] }) {
  const names = useMemo(() => envs.map((env) => env.environment), [envs]);
  const [environment, setEnvironment] = useState(names[0] ?? "");
  const [tab, setTab] = useState<Tab>("history");
  const [cases, setCases] = useState<EvalCase[]>([]);
  const [runs, setRuns] = useState<EvalRunInfo[]>([]);
  const [latest, setLatest] = useState<Map<string, boolean> | null>(null);
  const [harness, setHarness] = useState<MemoryHarnessState | null>(null);
  const [source, setSource] = useState("active");
  const [open, setOpen] = useState<EvalRun | null>(null);
  const [baselineId, setBaselineId] = useState("");
  const [baseline, setBaseline] = useState<EvalRun | null>(null);
  const [editing, setEditing] = useState<EvalCase | "new" | null>(null);
  const [loading, setLoading] = useState(false);
  const [running, setRunning] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => { if (!names.includes(environment)) setEnvironment(names[0] ?? ""); }, [names, environment]);

  const load = useCallback(async (name: string) => {
    const [caseList, runList, state] = await Promise.all([api.getEvalCases(name), api.getEvalRuns(name), api.getMemoryHarnessConfig(name)]);
    setCases(caseList.cases); setRuns(runList.runs); setHarness(state);
    if (runList.runs[0]) {
      const detail = await api.getEvalRun(runList.runs[0].id);
      setLatest(new Map(detail.results.map((result) => [result.case_id, result.passed])));
    } else setLatest(null);
    return runList.runs;
  }, []);

  useEffect(() => {
    if (!environment) return undefined;
    let cancelled = false;
    setLoading(true); setError(""); setNotice(""); setOpen(null); setBaseline(null); setBaselineId(""); setSource("active");
    load(environment).catch((failure) => { if (!cancelled) setError(message(failure, "평가 정보를 불러오지 못했습니다.")); }).finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [environment, load]);

  const guard = async (work: () => Promise<void>) => {
    setBusy(true); setError(""); setNotice("");
    try { await work(); } catch (failure) { setError(message(failure, "작업에 실패했습니다.")); } finally { setBusy(false); }
  };

  const chooseBaseline = useCallback(async (id: string) => {
    setBaselineId(id);
    setBaseline(id ? await api.getEvalRun(id) : null);
  }, []);

  const openRun = (info: EvalRunInfo, list: EvalRunInfo[] = runs) => guard(async () => {
    setOpen(await api.getEvalRun(info.id));
    const older = list[list.findIndex((item) => item.id === info.id) + 1];
    await chooseBaseline(older?.id ?? "");
  });

  const run = async () => {
    setRunning(true); setError(""); setNotice("");
    try {
      const chosen = source === "default" ? { source: "default" as const } : source.startsWith("v:") ? { source: "version" as const, version: Number(source.slice(2)) } : { source: "active" as const };
      const finished = await api.runEval({ environment, ...chosen });
      const list = await load(environment);
      setTab("history"); setOpen(finished);
      const older = list[list.findIndex((item) => item.id === finished.id) + 1];
      await chooseBaseline(older?.id ?? "");
    } catch (failure) { setError(message(failure, "평가를 실행하지 못했습니다.")); } finally { setRunning(false); }
  };

  const removeRun = async (info: { id: string }) => {
    if (!(await confirm({ title: "이 평가 기록을 삭제할까요?", destructive: true }))) return;
    void guard(async () => { await api.deleteEvalRun(info.id); setOpen(null); setBaseline(null); setBaselineId(""); await load(environment); });
  };

  const saveCase = async (question: string, rules: Parameters<typeof api.createEvalCase>[1]["rules"]) => {
    if (editing === "new") await api.createEvalCase(environment, { question, rules });
    else if (editing) await api.updateEvalCase(editing.id, { question, rules });
    setEditing(null);
    await load(environment);
  };
  const removeCase = async (testCase: EvalCase) => {
    if (!(await confirm({ title: "이 테스트 케이스를 삭제할까요?", description: "지난 평가 기록은 그대로 남습니다.", destructive: true }))) return;
    void guard(async () => { await api.deleteEvalCase(testCase.id); setEditing(null); await load(environment); });
  };
  const generate = () => guard(async () => {
    const made = await api.generateEvalCases(environment);
    setCases(made.cases);
    setNotice(made.created > 0 ? `테스트 케이스 ${made.created}개를 만들었습니다.` : "새로 만들 테스트 케이스가 없습니다. 인덱싱된 CWE마다 이미 테스트 케이스가 있습니다.");
  });

  if (names.length === 0) return <Message type="info">인덱싱된 환경이 없습니다.</Message>;

  const activeLabel = harness?.active_version ? `v${harness.active_version}` : "기본 설정";
  const sources = [
    { value: "active", label: `적용 중 · ${activeLabel}` },
    ...(harness?.active_version ? [{ value: "default", label: "기본 설정" }] : []),
    ...(harness?.versions ?? []).filter((version) => !version.active).map((version) => ({ value: `v:${version.version}`, label: `v${version.version}${version.note ? ` · ${version.note}` : ""}` })),
  ];
  const others = open ? runs.filter((info) => info.id !== open.id) : [];

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        {names.length > 1 && (
          <Select inline value={environment} onChange={(_event: unknown, change: { value?: string | number | boolean }) => setEnvironment(String(change.value))} style={{ width: 180, flex: "none" }} aria-label="환경">
            {names.map((name) => <Select.Option key={name} value={name} label={name} />)}
          </Select>
        )}
        <span className="text-sm opacity-70">평가할 하네스</span>
        <Select inline value={source} onChange={(_event: unknown, change: { value?: string | number | boolean }) => setSource(String(change.value))} style={{ width: 240, flex: "none" }} aria-label="평가할 하네스">
          {sources.map((item) => <Select.Option key={item.value} value={item.value} label={item.label} />)}
        </Select>
        <Button appearance="primary" label={running ? "평가 중…" : "평가 실행"} disabled={running || busy || cases.length === 0} onClick={() => void run()} />
        {cases.length === 0 && !loading && <span className="text-sm opacity-70">테스트 케이스를 먼저 만드세요.</span>}
      </div>
      {error && <Message type="error">{error}</Message>}
      {notice && <Message type="info">{notice}</Message>}

      {loading ? <WaitSpinner size="large" /> : (
        <>
          <TabBar activeTabId={tab} onChange={(_event: unknown, change: { selectedTabId?: string }) => { setTab(String(change.selectedTabId) as Tab); setOpen(null); }}>
            <TabBar.Tab tabId="history" label={`평가 이력 ${runs.length}`} />
            <TabBar.Tab tabId="cases" label={`테스트 케이스 ${cases.length}`} />
          </TabBar>
          {tab === "history" && (open
            ? <RunDetail run={open} baseline={baseline} others={others} baselineId={baselineId} busy={busy} onBaseline={(id) => void guard(() => chooseBaseline(id))} onBack={() => setOpen(null)} onDelete={() => removeRun(open)} />
            : <HistoryPanel runs={runs} busy={busy} onOpen={(info) => void openRun(info)} onDelete={removeRun} />)}
          {tab === "cases" && <CasesPanel cases={cases} latest={latest} busy={busy} onOpen={setEditing} onAdd={() => setEditing("new")} onGenerate={() => void generate()} />}
        </>
      )}

      {editing && <CaseSheet key={editing === "new" ? "new" : editing.id} editing={editing === "new" ? null : editing} onClose={() => setEditing(null)} onSave={saveCase} onDelete={editing === "new" ? undefined : () => removeCase(editing)} />}
    </div>
  );
}
