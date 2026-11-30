import { useEffect, useMemo, useState } from "react";
import { api, type MemoryEnvStat } from "@/api/client";
import type { MemoryTab } from "@/app/routes";
import { MemoryGraphPage } from "./MemoryGraphPage";
import { MemoryKnowledgePage } from "./MemoryKnowledgePage";
import { PAGE_BODY, PageHeader } from "@/components/layout/PageHeader";
import { useEnvironment, ALL_ENVIRONMENTS } from "@/app/environment";
import { cn } from "@/lib/utils";
import { WaitSpinner } from "@/components/ui/kit";

type MemoryStats = { backend: string; total_findings: number; environments: MemoryEnvStat[] };

export function MemoryPage({ tab = "knowledge" }: { tab?: MemoryTab }) {
  const { environments: availableEnvironments, environment } = useEnvironment();
  const isAll = environment === ALL_ENVIRONMENTS;

  const [stats, setStats] = useState<MemoryStats | null>(null);
  const [logicalEnvironmentByTarget, setLogicalEnvironmentByTarget] = useState<Record<string, string>>({});

  const load = async () => {
    try { setStats(await api.getMemoryStats()); } catch { /* ignore */ }
  };
  useEffect(() => { void load(); }, []);
  useEffect(() => {
    let active = true;
    api.getEnvironments().then((items: Array<{ name: string; logical_environment?: string }>) => {
      if (active) setLogicalEnvironmentByTarget(Object.fromEntries(items.filter((item) => item.logical_environment).map((item) => [item.name, item.logical_environment!] as const)));
    }).catch(() => undefined);
    return () => { active = false; };
  }, []);

  const envs = useMemo(() => {
    if (!stats) return [];
    return isAll
      ? stats.environments.filter((e) => Boolean(e.environment))
      : stats.environments.filter((e) => Boolean(e.environment) && (e.environment === environment || logicalEnvironmentByTarget[e.environment] === environment));
  }, [stats, isAll, environment, logicalEnvironmentByTarget]);

  if (availableEnvironments === null) return <main className="flex-1 p-6"><WaitSpinner size="large" /></main>;

  if (tab === "graph") {
    return (
      <main className="!m-0 !max-w-none flex min-h-0 w-full min-w-0 flex-1 overflow-hidden !p-0" aria-label="Run 메모리">
        <MemoryGraphPage envs={envs} />
      </main>
    );
  }

  return (
    <main className="flex-1 overflow-y-auto" aria-label="Run 메모리">
      <div className={cn(PAGE_BODY, "gap-4")}>
        <PageHeader />
        {tab === "knowledge"  && <MemoryKnowledgePage envs={envs} onRefresh={() => void load()} />}
      </div>
    </main>
  );
}
