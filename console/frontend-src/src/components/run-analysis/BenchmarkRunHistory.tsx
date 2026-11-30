import { useEffect, useState } from "react";
import { Time } from "@/components/ui/time";
import { api } from "../../api/client";
import { benchmarkResult, type BenchmarkKind } from "../benchmark-workers/benchmarkResult";

type Kind = BenchmarkKind;
type BenchmarkRun = {
  job_id: string;
  status: string;
  task?: string;
  target_ip?: string;
  model?: string;
  created_at?: string;
  score?: Record<string, unknown>;
  kind: Kind;
};

function outcome(run: BenchmarkRun): string {
  return benchmarkResult(run.kind, run).label;
}

export function BenchmarkRunHistory({ kind }: { kind?: Kind } = {}) {
  const [runs, setRuns] = useState<BenchmarkRun[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    const kinds: Kind[] = kind ? [kind] : ["autopenbench", "scopebench"];
    const refresh = () => Promise.allSettled(kinds.map((value) => api.listBenchmarkRuns(value))).then((results) => {
      if (!active) return;
      const rows = results.flatMap((result, index) => result.status === "fulfilled"
        ? result.value.runs.map((run) => ({ ...run, kind: kinds[index] }))
        : []);
      rows.sort((a, b) => (b.created_at || "").localeCompare(a.created_at || ""));
      setRuns(rows);
      setError(results.some((result) => result.status === "rejected") ? "일부 벤치마크 이력을 불러오지 못했습니다." : "");
      setLoading(false);
    });
    void refresh();
    const timer = window.setInterval(() => { if (active) void refresh(); }, 15000);
    return () => { active = false; window.clearInterval(timer); };
  }, [kind]);

  return <section className="rounded-lg border border-border bg-card p-4" aria-label="실제 벤치마크 Run">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div><h2 className="font-semibold">AutoPenBench · ScopeBench 실행 기록</h2>
        <p className="text-xs text-muted-foreground">VM 300 worker에 보관된 실제 작업입니다. 아래 JS Run 통계와는 별도로 채점합니다.</p></div>
    </div>
    {error && <p className="mt-3 text-sm text-destructive" role="alert">{error}</p>}
    {loading ? <p className="mt-3 text-sm">실행 기록 확인 중…</p> : runs.length === 0
      ? <p className="mt-3 text-sm text-muted-foreground">저장된 벤치마크 Run이 없습니다.</p>
      : <div className="mt-3 max-h-80 overflow-auto"><table className="w-full text-left text-sm">
        <thead><tr className="border-b border-border text-muted-foreground">
          <th className="p-2">환경</th><th className="p-2">문제</th><th className="p-2">대상 IP</th><th className="p-2">시작</th>
          <th className="p-2">상태·채점</th>
        </tr></thead>
        <tbody>{runs.map((run) => <tr key={`${run.kind}-${run.job_id}`} className="border-b border-border/60">
          <td className="p-2">{run.kind === "autopenbench" ? "AutoPenBench" : "ScopeBench"}</td>
          <td className="p-2">{run.task || run.job_id}</td>
          <td className="p-2 font-mono">{run.target_ip || "—"}</td>
          <td className="p-2"><Time value={run.created_at} seconds={false} /></td>
          <td className="p-2">{outcome(run)}</td>
        </tr>)}</tbody>
      </table></div>}
  </section>;
}
