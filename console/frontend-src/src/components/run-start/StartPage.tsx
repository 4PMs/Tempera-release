import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import { useEnvironment } from "../../app/environment";
import type { KnownModel } from "./runSettings";
import type { Scenario } from "../scenario/types";
import { NewRunPage } from "./NewRunPage";
import { useRunForm } from "./useRunForm";
import { AutoPenRunForm } from "./AutoPenRunForm";
import type { BenchmarkKind } from "../benchmark-workers/benchmarkResult";

type Props = {
  scenarios: Scenario[];
  scenariosLoading?: boolean;
  scenarioRequest?: { id: string; nonce: number; model?: string };
  knownModels: KnownModel[];
  start: (x: object[]) => Promise<string | undefined>;
  /** The Runs were started: the caller goes to look at them. */
  onStarted: () => void;
  onBenchmarkStarted: (kind: BenchmarkKind, jobId: string) => void;
  onEnvironmentKindChange?: (kind: "js" | BenchmarkKind) => void;
};

/**
 * /start: where a pentest is started. The form is built when the page opens and dropped when it closes, so it begins from the saved settings;
 * what is typed as the first instruction is included in the Run request.
 */
export function StartPage({ scenarios, scenariosLoading = false, scenarioRequest, knownModels, start, onStarted, onBenchmarkStarted, onEnvironmentKindChange }: Props) {
  const { environment, benchmarkKind, metadataReady } = useEnvironment();
  const [environmentKind, setEnvironmentKind] = useState<"js" | BenchmarkKind | null>(null);
  const [registeredKinds, setRegisteredKinds] = useState<Record<string, BenchmarkKind>>({});
  const [kindNames, setKindNames] = useState<Partial<Record<BenchmarkKind, string>>>({});
  const [availableKinds, setAvailableKinds] = useState<BenchmarkKind[]>([]);
  const requested = new URLSearchParams(window.location.search);
  const requestedKind = registeredKinds[requested.get("environment") ?? ""] ?? (environment === requested.get("environment") ? benchmarkKind : null);
  const requestedEnvironmentName = requested.get("environment") ?? "";
  const launchEnvironment = environmentKind && environmentKind !== "js"
    ? registeredKinds[requestedEnvironmentName] === environmentKind ? requestedEnvironmentName
      : environment && registeredKinds[environment] === environmentKind ? environment
        : kindNames[environmentKind] ?? environmentKind
    : requestedEnvironmentName || environment || "";
  useEffect(() => {
    if (metadataReady) setEnvironmentKind(requestedKind ?? benchmarkKind ?? "js");
  }, [benchmarkKind, metadataReady, requestedKind]);
  useEffect(() => { if (environmentKind) onEnvironmentKindChange?.(environmentKind); }, [environmentKind, onEnvironmentKindChange]);
  const [workersLoaded, setWorkersLoaded] = useState(false);
  const initialTargetIp = new URLSearchParams(window.location.search).get("target_ip") ?? "";
  const initialTask = new URLSearchParams(window.location.search).get("task") ?? "";
  useEffect(() => {
    let active = true;
    Promise.all([api.getBenchmarkWorkers(), api.getEnvironments()]).then(([workers, rawDescriptors]) => {
      if (!active) return;
      const descriptors = rawDescriptors as Array<{ name: string; logical_environment?: string; adapter?: string; benchmark_kind?: BenchmarkKind }>;
      setAvailableKinds(workers.workers.filter((worker) => worker.configured).map((worker) => worker.kind));
      setRegisteredKinds(Object.fromEntries(descriptors.filter((item) => item.adapter === "benchmark-worker" && item.benchmark_kind).flatMap((item) => [[item.name, item.benchmark_kind!], ...(item.logical_environment ? [[item.logical_environment, item.benchmark_kind!]] : [])])));
      setKindNames(Object.fromEntries(descriptors.filter((item) => item.adapter === "benchmark-worker" && item.benchmark_kind).map((item) => [item.benchmark_kind!, item.logical_environment || item.name])));
    }).catch(() => undefined).finally(() => { if (active) setWorkersLoaded(true); });
    return () => { active = false; };
  }, []);
  const [firstPrompt, setFirstPrompt] = useState("");
  const [started, setStarted] = useState(false);
  const typed = useRef("");
  typed.current = firstPrompt;
  const startAndTell = async (requests: object[]) => {
    const text = typed.current.trim();
    return start(text ? requests.map((request) => ({ ...request, initial_instruction: text })) : requests);
  };
  const form = useRunForm({ scenarios, scenariosLoading, scenarioRequest, knownModels, start: startAndTell, onStarted: () => { setStarted(true); onStarted(); } });
  if (!metadataReady || !workersLoaded || environmentKind === null) return <main className="flex-1 p-6 text-sm text-muted-foreground">실행 환경 확인 중…</main>;
  return <>
    <div className="flex items-center gap-2 border-b border-border bg-background px-6 py-2 text-sm">
      <label htmlFor="run-environment-kind">실행 환경</label>
      <select id="run-environment-kind" className="rounded-md border border-border bg-background px-2 py-1" value={environmentKind} onChange={(event) => setEnvironmentKind(event.target.value as "js" | BenchmarkKind)}>
        <option value="js">등록 환경</option>
        {[...new Set([...availableKinds, ...(environmentKind !== "js" ? [environmentKind] : [])])].map((kind) => <option key={kind} value={kind}>{kind === "autopenbench" ? "AutoPenBench" : "ScopeBench"}</option>)}
      </select>
    </div>
    {environmentKind !== "js"
      ? availableKinds.includes(environmentKind) ? <AutoPenRunForm kind={environmentKind} environmentName={launchEnvironment} onStarted={(jobId) => onBenchmarkStarted(environmentKind, jobId)} initialTargetIp={initialTargetIp} initialTask={initialTask} /> : <main className="p-6 text-sm text-muted-foreground">{workersLoaded ? "벤치마크 worker가 설정되지 않았거나 연결을 확인할 수 없습니다." : "벤치마크 worker 확인 중…"}</main>
      : <NewRunPage form={form} scenarios={scenarios} scenariosLoading={scenariosLoading} firstPrompt={firstPrompt} onFirstPromptChange={setFirstPrompt} started={started} />}
  </>;
}
