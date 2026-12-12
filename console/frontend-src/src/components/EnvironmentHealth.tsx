import { useEffect, useState } from "react";
import { api } from "../api/client";
import { ENVIRONMENT_STATUS_DEFINITIONS, getEnvironmentStatusToken, type EnvironmentStatusToken } from "../constants/status";
import { t } from "../i18n";
import { cn } from "../lib/utils";
import { Button, Dropdown, Progress } from "@/components/ui/kit";
import type { PageRun } from "./run-history/types";

const TONE = { neutral: "bg-muted-foreground/50", success: "bg-success-solid", warning: "bg-warning-solid", danger: "bg-destructive-solid" } as const;
const CHIP_LABEL: Record<EnvironmentStatusToken, string> = { checking: "확인 중", ready: "환경 정상", degraded: "환경 점검 필요", offline: "환경 오프라인" };
/** Every service the Console can report on, in display order. A deployment shows the ones its status call returns: the standalone release has no Attacker or Model relay, and a Target is an environment of its own, not a service. */
const KNOWN_CHECKS: readonly (readonly [string, string])[] = [
  ["console", "Console"],
  ["gateway", "Gateway"],
  ["tool_runner", "Tool runner"],
  ["attacker", "Attacker"],
  ["model_relay", "Model relay"],
];

/** Header status chip; the popover lists each service and how it is doing. */
/** The Runs listed with a bar in the popover; the rest are counted. */
const RUNS_SHOWN = 3;
const percent = (run: PageRun) => {
  const step = run.step ?? run.steps;
  return step != null && run.max_steps ? Math.min(100, Math.round((step / run.max_steps) * 100)) : null;
};

export function EnvironmentHealth({ className, runningCount = 0, activeRuns = [], batchProgress, onOpenRuns, onOpenRun }: { className?: string; runningCount?: number; activeRuns?: PageRun[]; onOpenRun?: (runId: string) => void; batchProgress?: { completed: number; total: number } | null; onOpenRuns?: () => void }) {
  const [state, setState] = useState<Record<string, { status?: string; latency_ms?: number; ready?: boolean }>>();
  useEffect(() => {
    // The status call can take several seconds (Docker/relay probes). Poll with a
    // chained timeout so requests never overlap and starve the browser's
    // per-host connection pool, which delayed /api/runs by ~10s.
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const load = () => Promise.all([
      api.getEnvStatus().catch(() => ({})),
      api.getHealthz().catch(() => ({ status: "offline" })),
    ]).then(([environment, consoleHealth]) => setState({
      ...environment,
      console: consoleHealth,
      gateway: environment.gateway?.ready ? { ...environment.gateway, status: "ready" } : environment.gateway,
    })).catch(() => setState(undefined)).finally(() => {
      if (!cancelled) timer = setTimeout(load, document.hidden ? 15000 : 5000);
    });
    load();
    return () => { cancelled = true; if (timer !== undefined) clearTimeout(timer); };
  }, []);
  // A service the deployment does not have (the standalone/development stack runs the Agent inside the Console and
  // has no Tool Runner) is not reported at all: listed as "offline" it read as a broken installation.
  const checks = KNOWN_CHECKS.filter(([key]) => key === "console" || (state != null && key in state && state[key]?.status !== "not_configured"));
  const tokens = checks.map(([key]) => getEnvironmentStatusToken(state?.[key]?.status));
  const overall: EnvironmentStatusToken = tokens.includes("offline") ? "offline" : tokens.includes("degraded") ? "degraded" : tokens.every((token) => token === "ready") ? "ready" : "checking";
  const summary = ENVIRONMENT_STATUS_DEFINITIONS[overall];
  const toggleLabel = (
    <span className="inline-flex items-center gap-2">
      <i className={cn("size-2 rounded-full", TONE[summary.tone], runningCount > 0 && "animate-pulse")} />
      <span className="max-md:hidden">{t(CHIP_LABEL[overall])}</span>
      {runningCount > 0 && <span className="tabular-nums opacity-70">{t("실행 중")} {runningCount}</span>}
    </span>
  );
  return (
    <Dropdown toggle={<Button appearance="subtle" className="h-9 md:h-[30px]" aria-label={`${t("환경")}: ${summary.label}`} label={toggleLabel} />}>
      <div className={cn("space-y-3 p-3", className)} style={{ minWidth: 280 }}>
        <div className="text-xs font-medium opacity-70">{t("환경")}</div>
        <div className="space-y-2">
          {checks.map(([key, name]) => {
            const item = state?.[key] || { status: "checking" };
            const itemStatus = ENVIRONMENT_STATUS_DEFINITIONS[getEnvironmentStatusToken(item.status)];
            const healthLabel = `${name}: ${String(item.status).replace(/_/g, " ")}${item.latency_ms != null ? ` (${item.latency_ms} ms)` : ""}`;
            return (
              <div key={key} aria-label={healthLabel} className="flex items-center gap-2 text-sm">
                <i className={cn("size-2 rounded-full", TONE[itemStatus.tone])} />
                <span>{name}</span>
                <span className="ml-auto font-medium">{itemStatus.label}</span>
                {item.latency_ms != null && <small className="w-12 text-right text-xs tabular-nums opacity-70">{item.latency_ms}ms</small>}
              </div>
            );
          })}
        </div>
        {runningCount > 0 && (
          <div className="space-y-2.5 border-t border-border pt-3">
            <div className="flex items-center justify-between text-xs font-medium opacity-70">
              <span>{t("실행 중")} {runningCount}</span>
              {batchProgress && batchProgress.total > 0 && <span className="tabular-nums">{batchProgress.completed}/{batchProgress.total}</span>}
            </div>
            {activeRuns.slice(0, RUNS_SHOWN).map((run) => {
              const value = percent(run);
              return (
                <button key={run.run_id} type="button" onClick={() => onOpenRun?.(run.run_id)} className="block w-full space-y-1 rounded-md border-0 bg-transparent p-0 text-left shadow-none hover:opacity-80">
                  <div className="flex items-baseline justify-between gap-2 text-xs">
                    <span className="truncate">{run.scenario ?? run.run_id}</span>
                    <span className="shrink-0 tabular-nums opacity-70">{value != null ? `${value}%` : `${run.step ?? run.steps ?? 0} step`}</span>
                  </div>
                  {value != null && <Progress percentage={value} />}
                </button>
              );
            })}
            {activeRuns.length > RUNS_SHOWN && <div className="text-xs opacity-70">+{activeRuns.length - RUNS_SHOWN}</div>}
            {onOpenRuns && <Button appearance="secondary" label={t("보기")} onClick={onOpenRuns} />}
          </div>
        )}
      </div>
    </Dropdown>
  );
}
