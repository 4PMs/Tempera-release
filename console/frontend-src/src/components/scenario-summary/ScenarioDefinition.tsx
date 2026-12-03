import { useEffect, useState } from "react";
import { t, useLang } from "@/i18n";
import { api } from "../../api/client";
import { cweTitle } from "../../constants/cweNames";
import { catalogSteps, type CatalogDetail } from "../scenario-builder/catalogModel";
import { builderText } from "../scenario-builder/catalogCopy";
import { Button } from "../ui/button";

/** A scenario's saved definition exists independently of its execution history. */
export function ScenarioDefinition({ scenarioId }: { scenarioId: string }) {
  useLang();
  const [detail, setDetail] = useState<CatalogDetail | null>(() => api.cachedScenarioDefinition(scenarioId));
  const [failed, setFailed] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    setDetail(api.cachedScenarioDefinition(scenarioId)); setFailed(false);
    api.getScenarioDefinition(scenarioId).then((value: CatalogDetail) => { if (active) setDetail(value); }).catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [scenarioId, revision]);
  if (failed) return <section role="alert" className="flex items-center justify-between gap-3 rounded-lg border border-border bg-card p-5 text-sm"><span>{t("시나리오 정보를 불러오지 못했습니다.")}</span><Button variant="outline" size="sm" onClick={() => setRevision((value) => value + 1)}>{t("다시 시도")}</Button></section>;
  if (!detail) return <div role="status" className="h-44 animate-pulse rounded-lg border border-border bg-card p-5 text-sm text-muted-foreground">{t("불러오는 중")}</div>;
  const goal = detail.document?.goal?.description || detail.document?.task_modules?.goal?.objective;
  const evidence = detail.document?.goal?.evidence_required ?? detail.document?.task_modules?.goal?.evidence_required ?? [];
  const cwes: Array<{ id: string; name?: string }> = detail.taxonomy?.cwe ?? (detail.cwe_ids ?? []).map((id) => ({ id }));
  const steps = catalogSteps(detail);
  return <section aria-label={t("시나리오 정보")} className="overflow-hidden rounded-lg border border-border bg-card">
    <header className="border-b border-border px-5 py-4"><p className="m-0 mb-1 font-mono text-xs text-muted-foreground">{detail.id}</p><h1 className="m-0 text-xl font-semibold">{builderText(detail.title || detail.id)}</h1></header>
    <div className="grid gap-6 p-5 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <div className="min-w-0 space-y-5">
        {goal && <div><h2 className="m-0 mb-2 text-sm font-semibold">{t("공격·탐지 목표")}</h2><p className="m-0 whitespace-pre-wrap break-words text-sm leading-relaxed text-muted-foreground">{builderText(goal)}</p></div>}
        {steps.length > 0 && <div><h2 className="m-0 mb-3 text-sm font-semibold">{t("공격 단계")} <span className="ml-1 tabular-nums text-muted-foreground">{steps.length}</span></h2><ol className="m-0 list-none space-y-2 p-0">{steps.map((step, index) => <li key={step.id} className="flex gap-3 rounded-lg border border-border p-3"><span className="grid size-6 shrink-0 place-items-center rounded-full bg-accent text-xs tabular-nums">{index + 1}</span><div className="min-w-0 flex-1"><h3 className="m-0 break-words text-sm font-medium">{builderText(step.name)}</h3>{typeof step.condition === "string" ? <p className="m-0 mt-1 break-words text-xs leading-relaxed text-muted-foreground">{builderText(step.condition)}</p> : step.condition != null && <details className="mt-2 text-xs text-muted-foreground"><summary className="cursor-pointer">{t("단계 판정 기준")}</summary><pre className="mt-2 whitespace-pre-wrap break-words font-mono">{JSON.stringify(step.condition, null, 2)}</pre></details>}</div></li>)}</ol></div>}
      </div>
      <div className="min-w-0 space-y-5">
        {cwes.length > 0 && <div><h2 className="m-0 mb-2 text-sm font-semibold">CWE</h2><ul className="m-0 list-none space-y-2 p-0">{cwes.map((cwe) => <li key={cwe.id} className="rounded-lg bg-muted/50 p-3"><span className="font-mono text-xs">{cwe.id}</span><p className="m-0 mt-1 text-sm text-muted-foreground">{cweTitle(cwe.id, cwe.name)}</p></li>)}</ul></div>}
        {evidence.length > 0 && <div><h2 className="m-0 mb-2 text-sm font-semibold">{t("필요 증거")}</h2><ul className="m-0 list-disc space-y-1 pl-4 text-sm leading-relaxed text-muted-foreground">{evidence.map((item, index) => <li key={index}>{builderText(item)}</li>)}</ul></div>}
      </div>
    </div>
  </section>;
}
