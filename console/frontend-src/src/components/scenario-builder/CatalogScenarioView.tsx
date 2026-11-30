import "@xyflow/react/dist/style.css";
import { useEffect, useMemo, useState } from "react";
import { Background, Controls, MarkerType, Position, ReactFlow, ReactFlowProvider, useReactFlow, type Edge, type Node } from "@xyflow/react";
import { t } from "@/i18n";
import { api } from "../../api/client";
import { Button } from "../ui/button";
import { useColorMode } from "../ui/graph/useColorMode";
import { catalogSteps, conditionEntries, type CatalogDetail } from "./catalogModel";
import { builderText } from "./catalogCopy";

function StageGraph({ detail }: { detail: CatalogDetail }) {
  const steps = useMemo(() => catalogSteps(detail), [detail]);
  const [selected, setSelected] = useState<string | null>(null);
  const flow = useReactFlow();
  const mode = useColorMode();
  const nodes: Node[] = steps.map((step, index) => ({
    id: step.id, position: { x: index * 300, y: 40 }, sourcePosition: Position.Right, targetPosition: Position.Left,
    data: { label: <div className="space-y-1 text-left"><span className="block text-xs text-muted-foreground">{t("공격 단계")} {index + 1}</span><span className="block break-words text-sm font-medium">{builderText(step.name)}</span></div> },
    selected: selected === step.id,
    style: { width: 240, padding: 16, background: "var(--card)", color: "var(--foreground)", borderColor: selected === step.id ? "var(--primary)" : "var(--border)", borderRadius: 12 },
  }));
  const edges: Edge[] = steps.slice(1).map((step, index) => ({ id: `${steps[index].id}>${step.id}`, source: steps[index].id, target: step.id, type: "smoothstep", markerEnd: { type: MarkerType.ArrowClosed }, style: { stroke: "var(--muted-foreground)" } }));
  useEffect(() => { setSelected(null); const timer = window.setTimeout(() => void flow.fitView({ padding: 0.2, maxZoom: 1 }), 0); return () => window.clearTimeout(timer); }, [detail.id, steps.length, flow]);
  const active = steps.find((step) => step.id === selected);
  const verdictLabel = (key: string) => ({ kind: t("유형"), action: t("동작"), target: t("공격 대상"), method: t("요청 방식"), path: t("경로"), path_prefix: t("경로 접두사"), status: t("응답 상태 코드"), matched_markers: t("일치 표식"), authenticated: t("인증됨"), operation: t("작업"), activity: t("활동"), ownership_proven: t("소유권 확인"), actor_user: t("행위자 계정"), owner_user: t("소유자 계정"), realized_outcome: t("확인된 결과"), condition: t("판정 조건") }[key] ?? key);
  const verdictValue = (value: unknown): string => typeof value === "boolean" ? (value ? t("예") : t("아니요")) : typeof value === "string" ? builderText(value) : JSON.stringify(value);
  return <>
    <div className="min-h-[300px] flex-1" aria-label={t("공격 단계 순서")}>
      {steps.length ? <ReactFlow nodes={nodes} edges={edges} colorMode={mode} fitView fitViewOptions={{ padding: 0.2, maxZoom: 1 }} nodesConnectable={false} nodesDraggable={false} onNodeClick={(_event, node) => setSelected(node.id)} proOptions={{ hideAttribution: true }}><Background gap={24} /><Controls showInteractive={false} /></ReactFlow> : <div className="grid h-full place-items-center text-sm text-muted-foreground">{t("등록된 공격 단계가 없습니다.")}</div>}
    </div>
    <section className="h-60 shrink-0 overflow-auto border-t border-border bg-card p-4" aria-label={t("시나리오 상세")}>
      <div className="mb-3 flex items-center justify-between gap-3"><h2 className="m-0 text-sm font-semibold">{builderText(active?.name ?? detail.title ?? detail.id)}</h2><span className="text-xs text-muted-foreground">{t("공격 단계 {n}개", { n: steps.length })}</span></div>
      {detail.document?.goal?.description && <details className="my-3 text-sm text-muted-foreground"><summary className="cursor-pointer">{t("목표 원문")}</summary><p className="whitespace-pre-wrap">{detail.document.goal.description}</p></details>}
      {active ? <><h3 className="mt-3 text-xs font-medium">{t("단계 판정 기준")}</h3><dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 rounded-lg bg-muted/50 p-3 text-xs">{conditionEntries(active.condition).map(({ key, value }) => <div className="contents" key={key}><dt className="font-medium text-muted-foreground">{verdictLabel(key)}</dt><dd className="m-0 break-words">{verdictValue(value)}</dd></div>)}</dl><details className="mt-2 text-xs text-muted-foreground"><summary className="cursor-pointer">{t("판정 기준 원문")}</summary><pre className="mt-2 whitespace-pre-wrap break-words">{JSON.stringify(active.condition, null, 2)}</pre></details></> : <ol className="list-decimal space-y-1.5 pl-5 text-sm">{steps.map((step) => <li key={step.id}><button type="button" className="text-left hover:text-primary focus-visible:outline-primary" onClick={() => setSelected(step.id)}>{builderText(step.name)}</button></li>)}</ol>}
    </section>
  </>;
}

/** Read the existing catalog definition without inventing a physical topology or changing it. */
export function CatalogScenarioView({ scenarioId }: { scenarioId: string }) {
  const [detail, setDetail] = useState<CatalogDetail | null>(null);
  const [failed, setFailed] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true; setDetail(null); setFailed(false);
    api.getScenario(scenarioId).then((value: CatalogDetail) => { if (active) setDetail(value); }).catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [scenarioId, revision]);
  if (failed) return <div role="alert" className="grid flex-1 place-content-center gap-3 text-center text-sm"><p>{t("시나리오 정보를 불러오지 못했습니다.")}</p><Button variant="outline" onClick={() => setRevision((value) => value + 1)}>{t("다시 시도")}</Button></div>;
  if (!detail) return <div className="grid flex-1 place-items-center text-sm text-muted-foreground">{t("불러오는 중")}</div>;
  return <div className="flex min-h-0 flex-1 flex-col"><ReactFlowProvider><StageGraph detail={detail} /></ReactFlowProvider></div>;
}
