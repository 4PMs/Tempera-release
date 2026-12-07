import { useEffect, useState, type ReactNode } from "react";
import { t } from "@/i18n";
import { api } from "../../api/client";
import { coverageOf, endedOnReservation, outcomeOf, reasonLabel, tokensOf } from "../live/orchestration";
import { clock, modelUse, OBJECTIVE, progressEvents, STATE, TRUST, VERDICT } from "./schedulerModel";

type Any = Record<string, any>;
const POLL_MS = 2500;
const num = (value: unknown) => (value == null ? "—" : Number(value).toLocaleString());
const money = (value: unknown) => (value == null ? "—" : `$${value}`);
const Muted = ({ children }: { children: ReactNode }) => <span className="text-muted-foreground">{children}</span>;
const Th = ({ children }: { children: ReactNode }) => <th className="px-2 py-1 text-left text-xs font-medium text-muted-foreground">{children}</th>;
const Td = ({ children }: { children?: ReactNode }) => <td className="px-2 py-1 align-top">{children}</td>;
const Table = ({ head, rows }: { head: string[]; rows: ReactNode[][] }) => (
  <table className="w-full text-sm"><thead><tr>{head.map((name) => <Th key={name}>{t(name)}</Th>)}</tr></thead>
    <tbody>{rows.length ? rows.map((row, i) => <tr key={i}>{row.map((cell, j) => <Td key={j}>{cell}</Td>)}</tr>) : <tr><Td>—</Td></tr>}</tbody></table>
);
const Block = ({ title, children }: { title: string; children: ReactNode }) => (
  <details className="mt-3"><summary className="cursor-pointer text-[13px] font-medium">{t(title)}</summary>{children}</details>
);
const completion = (c: Any | null | undefined) => {
  if (!c) return "—";
  const trust = c.trust && c.trust !== "none" ? ` · ${t("증적 수준")} ${t(TRUST[c.trust] ?? c.trust)}` : "";
  return <>{c.complete ? t("충족") : t("거부")} · {t(reasonLabel(c.reason))}{trust}{c.unmet?.length ? <div className="text-xs text-muted-foreground">{c.unmet.join(", ")}</div> : null}</>;
};
const execution = (i: Any) => i.state === "open" && i.waiting_on?.length ? t("대기 (선행: {ids})", { ids: i.waiting_on.join(", ") }) : `${t(STATE[i.state] ?? i.state)}${i.status_reason ? ` · ${t(reasonLabel(i.status_reason))}` : ""}`;

function Summary({ view }: { view: Any }) {
  const [label, tone] = outcomeOf(view.termination, view._status);
  const [covered, total] = coverageOf(view);
  const usage = view.model_usage ?? {};
  const ledger = usage.budget_state;
  const active = (view.workers ?? []).filter((w: Any) => w.current_intent).length;
  const count = view.worker_count ?? view.workers?.length ?? 0;
  const parts: ReactNode[] = [
    <Muted key="h">{t("실행 구성")}</Muted>,
    <span key="w">{active ? t("Worker 실행 중 {a}/{b}", { a: active, b: count }) : t("Worker {n}개", { n: count })}</span>,
    <span key="o" className="inline-flex items-center gap-1.5"><span aria-hidden className={`inline-block size-2 rounded-full border-[1.5px] border-current ${tone === "ok" || tone === "bad" ? "bg-current" : ""}`} />{t(label)}</span>,
    <span key="c">{total ? t("Coverage {a}/{b}", { a: covered, b: total }) : t("Coverage 항목 없음")}</span>,
    <span key="t">{t("토큰")} {num(tokensOf(view))}{view._budget ? ` / ${num(view._budget)}` : ""}</span>,
  ];
  if (endedOnReservation(ledger)) parts.push(<span key="r" className="text-muted-foreground" title={t("모델 호출 전에 예약하는 양(요청 크기와 출력 여유)이 남은 예산 {n}을 넘어 호출하지 않고 종료했습니다. 예약량은 기록되지 않습니다", { n: num(ledger.remaining) })}>{t("남은 예산이 다음 호출 예약량보다 작음")}</span>);
  parts.push(<Muted key="m">{usage.cost_usd == null ? t("비용 측정되지 않음") : `${t("비용")} $${usage.cost_usd}${usage.cost_complete ? "" : ` ${t("(일부 호출만)")}`}`}</Muted>);
  return <>{parts.map((part, i) => <span key={i} className="inline-flex items-center gap-2">{i > 0 && <span aria-hidden className="text-muted-foreground">·</span>}{part}</span>)}</>;
}

function Detail({ view }: { view: Any }) {
  const term = view.termination;
  const usage = view.model_usage ?? {};
  const fv = view.finding_verification;
  const agents = Object.entries(usage.by_agent ?? {}) as [string, Any][];
  const r = view.resources ?? {};
  const v = view.verification ?? {};
  const events = progressEvents(view.progress?.events, t);
  return <>
    {term && <p className="m-0 text-sm">{t("종료 사유")}: <strong>{t(reasonLabel(term.reason))}</strong>{term.outcome === "partial_complete" ? ` ${t("(목표 완료 아님)")}` : ""}{term.error ? ` · ${term.error}` : ""}{term.goal_met === false ? ` · ${t("목표 미달성")}` : ""}</p>}
    <Block title="Worker와 Intent">
      <div className="mt-2"><Table head={["Worker", "현재 Intent", "배정 Intent", "관측"]} rows={(view.workers ?? []).map((w: Any) => [w.worker, w.current_intent || "—", w.intents.length, w.observations])} /></div>
      <div className="mt-3"><Table head={["Intent", "Worker", "상태", "선행", "시작", "종료", "독립 완료 검증", "관측"]} rows={(view.intents ?? []).map((i: Any) => [i.intent_id, i.worker || "—", execution(i), (i.depends_on ?? []).join(", ") || "—", clock(i.started_at), clock(i.ended_at), completion(i.completion), (i.observation_ids ?? []).length])} /></div>
    </Block>
    <p className="mt-3 text-xs text-muted-foreground">{t("토큰")}: {agents.map(([k, a]) => `${k} ${a.total_tokens == null ? t("측정 안 됨") : num(a.total_tokens)}`).join(" · ") || t("기록 없음")}{usage.cost_usd != null ? ` · ${t("비용")} $${usage.cost_usd}${usage.cost_complete ? "" : ` ${t("(일부 미집계)")}`}` : ""}. {t("Worker는 도구를 호출하고, 토큰과 비용은 역할별로 집계합니다.")}</p>
    <Block title="역할별 실행">
      {view.agents && <><Table head={["역할", "구현", "모델 호출", "토큰", "비용"]} rows={Object.entries(view.agents).map(([name, a]: [string, any]) => [name, a.component || "—", modelUse(a, t), a.total_tokens ?? "—", money(a.cost_usd)])} />
        <p className="mt-1 text-xs text-muted-foreground">{t("Pentest는 ActionBoundary를 통해 대상에 접근하는 실행기이며 모델은 실행 전 제약 검토에만 씁니다. 검증은 규칙으로 판정되면 모델을 호출하지 않습니다.")}</p></>}
    </Block>
    <Block title="목표와 Coverage"><Table head={["목표", "상태", "확보/필요", "남은 공백", "관련 Intent", "검증된 증적"]} rows={(view.objectives ?? []).map((o: Any) => [o.text || o.objective_id, t(OBJECTIVE[o.status] ?? o.status), `${(o.coverage ?? []).filter((c: Any) => c.state === "covered").length}/${(o.coverage ?? []).length}`, (o.gaps ?? []).join(", ") || "—", (o.intents ?? []).join(", ") || "—", (o.evidence_refs ?? []).length])} /></Block>
    <Block title="Scheduler 선택 근거"><Table head={["Intent", "Worker", "점수", "선택 근거", "후보", "제외"]} rows={(view.scheduling ?? []).map((d: Any) => [d.intent_id || "—", d.worker || "—", Number(d.score).toFixed(1), d.rationale || "—", d.considered, (d.skipped ?? []).map((x: Any) => t(reasonLabel(String(x.reason ?? "").split(":")[0]))).join(", ") || "—"])} /></Block>
    <Block title="공유 자원">
      <p className="text-sm">{t("사용 중")}: {(r.leases ?? []).map((l: Any) => `${l.resource}(${l.intent_id || "?"}${l.state === "unknown" ? ` · ${t("상태 불명, 운영자 확인 필요")}` : ""})`).join(", ") || t("없음")}</p>
      <p className="text-sm">{t("대기")}: {(r.waiting ?? []).map((w: Any) => `${w.intent_id} → ${w.reason}`).join(", ") || t("없음")}</p>
    </Block>
    <Block title="독립 검증 결과">
      <Table head={["Intent", "판정", "부족한 증적", "검증 한계", "추가 검증 요청"]} rows={(v.judgements ?? []).map((j: Any) => [j.intent_ref || j.intent_id, `${t(VERDICT[j.verdict] ?? j.verdict ?? "—")} · ${t(reasonLabel(j.reason))}`, (j.missing_evidence ?? []).join(", ") || "—", (j.verification_limits ?? []).join(" / ") || "—", (j.request_more ?? []).map((x: Any) => `${x.kind} ${x.method || ""} ${x.url || ""}`).join(", ") || "—"])} />
      <p className="mt-1 text-xs text-muted-foreground">{t("추가 검증 요청 처리")}: {(v.followups ?? []).map((f: Any) => `${f.intent_id}: ${(f.admitted ?? []).length ? t("승인되어 Intent 생성") : f.rejected || t("재계획 요청")}`).join(" · ") || t("없음")}</p>
    </Block>
    <Block title="진행 정체와 재계획"><p className="text-sm">{events.join(" · ") || t("정체 없음")}</p></Block>
    <p className="mt-1 text-xs text-muted-foreground">{t("Finding 검증(참고용)")}: {fv ? (fv.results ?? []).map((x: Any) => t(VERDICT[x.verdict] ?? x.verdict ?? "오류")).join(", ") || t("결과 없음") : t("이 Run에서는 실행되지 않음")} — {t("Intent 완료 검증과 별개입니다.")}</p>
  </>;
}

/** Analysis, flow page: what the Run's scheduler did, from the stored orchestration data. Nothing here is estimated; a value that was not stored shows as a dash. */
export function SchedulerPanel({ runId }: { runId: string }) {
  const [view, setView] = useState<Any | null>(null);
  useEffect(() => {
    setView(null);
    let active = true;
    let timer: number | undefined;
    const load = async () => {
      const [orchestration, control, usage] = await Promise.allSettled([api.getRunOrchestration(runId), api.getRunControl(runId), api.getUsage(runId)]);
      if (!active) return;
      if (orchestration.status === "fulfilled" && orchestration.value) {
        const c = control.status === "fulfilled" ? control.value : null;
        const u = usage.status === "fulfilled" ? usage.value : null;
        setView({ ...orchestration.value, _status: c?.status ?? null, _budget: Number.isInteger(u?.budget) ? u.budget : null });
      }
      timer = window.setTimeout(() => void load(), POLL_MS);
    };
    void load();
    return () => { active = false; window.clearTimeout(timer); };
  }, [runId]);
  if (!view) return null;
  if (!view.available) return <div className="shrink-0 border-t border-border px-4 py-3 text-[13px] text-muted-foreground">{t("실행 구성: 저장된 작업 데이터가 아직 없습니다.")}</div>;
  return (
    <section className="max-h-1/2 shrink-0 overflow-auto border-t border-border bg-background" aria-label={t("실행 구성")}>
      <details className="pl-4 pr-[72px]">
        <summary className="flex min-h-10 cursor-pointer flex-wrap items-center gap-x-2 gap-y-1 text-[13px] tabular-nums"><Summary view={view} /><span className="ml-auto text-muted-foreground">{t("상세 보기")}</span></summary>
        <div className="pb-4 pt-1"><Detail view={view} /></div>
      </details>
    </section>
  );
}
