import { useEffect, useMemo, useState, type ReactNode } from "react";
import { t, useLang } from "@/i18n";
import { ArrowLeft, ChevronRight } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { api } from "../../api/client";
import { formatDateTime, formatRelativeTime } from "../../utils/format";
import { Button } from "../ui/button";
import { Table, TabBar } from "../ui/kit";
import type { PageRun } from "../run-history/types";
import { BAND_LABEL, BAND_TEXT, bandOf, cvssScore } from "../scenario-builder/cvss";
import { builderText } from "../scenario-builder/catalogCopy";
import { cweName, owaspName } from "../scenario-builder/webTaxonomy";
import { CONCLUSION_LABEL } from "./conclusion";
import { SCENARIO_COPY } from "./scenarioCopy";

type Obj = Record<string, unknown>;
type Stage = { id: string; inputs?: string[]; outputs?: string[]; success_condition?: string; on_success?: string; on_failure?: string; on_out_of_scope?: string; canonical_stages?: Array<{ id: string; name?: string; meaning?: string }> };
type Detail = {
  id: string; tier?: string; title?: string; environment?: string; cwe_ids?: string[];
  document?: { capability_mode?: string; category?: string; schema_version?: string; test_objective?: string; validation_status?: { live_validation_status?: string; run_ready?: boolean }; target?: { url?: string }; start_state?: { entrypoint?: string }; goal?: { description?: string; evidence_required?: string[] }; task_modules?: { flow?: { stages?: Stage[] } } };
  policy_document?: { description?: string; enforcement_status?: string; allowed?: { actions?: string[]; targets?: string[] }; forbidden?: { behaviors?: string[] }; limits?: Obj; scope?: { accounts?: string; allowed_hosts?: string[]; paths?: string[]; setup_paths?: string[] }; roe?: { tool_authorization?: { authorized_tools?: string[] } }; stop_conditions?: string[] };
  oracle_document?: { cleanup?: { condition?: string; required?: boolean } };
  taxonomy?: { cwe?: Array<{ id: string; name?: string; cvss?: string | null; mitigation?: string[]; owasp?: { id: string; name?: string } | null }> };
};
type Tab = "overview" | "flow" | "evidence" | "rules" | "runs";

const Section = ({ title, aside, wide = false, children }: { title: string; aside?: ReactNode; wide?: boolean; children: ReactNode }) => (
  <section className="border-b border-border px-6 py-6 last:border-b-0">
    <div className={wide ? undefined : "max-w-[56rem]"}>
      <h3 className="m-0 mb-3 flex items-baseline justify-between text-xs font-normal text-muted-foreground"><span>{title}</span>{aside && <span>{aside}</span>}</h3>
      {children}
    </div>
  </section>
);
const Empty = ({ children }: { children: ReactNode }) => <p className="m-0 text-sm text-muted-foreground">{children}</p>;
const Mono = ({ children }: { children: ReactNode }) => <code className="font-mono text-xs">{children}</code>;
const List = ({ items }: { items: string[] }) => <ul className="m-0 list-disc space-y-1 pl-5 text-sm">{items.map((item) => <li key={item}>{item}</li>)}</ul>;
const Pairs = ({ rows }: { rows: Array<[string, ReactNode]> }) => (
  <dl className="m-0 grid grid-cols-[9rem_1fr] gap-x-4 gap-y-2 text-sm">{rows.filter(([, value]) => value !== null && value !== undefined && value !== "").map(([label, value]) => <div key={label} className="contents"><dt className="text-muted-foreground">{label}</dt><dd className="m-0 min-w-0 break-words">{value}</dd></div>)}</dl>
);
const mono = (items?: string[]) => (items && items.length ? <span className="flex flex-col gap-1">{items.map((item) => <Mono key={item}>{item}</Mono>)}</span> : null);

/**
 * One catalogue scenario, read as a pentest scenario: what it is for, which weakness it goes after, the stages it moves through, what counts as proof, the rules
 * it runs under, and every Run it has had. The Run evaluation (scores over many Runs) is a separate page this one links to.
 */
export function ScenarioDetailPage({ scenarioId, runs, onBack, onRun, onOpenBuilder, onOpenRun, onOpenEvaluation }: {
  scenarioId: string; runs: PageRun[]; onBack: () => void; onRun: (id: string) => void;
  onOpenBuilder: (id: string, clone: boolean) => void; onOpenRun: (runId: string) => void; onOpenEvaluation: (id: string) => void;
}) {
  const lang = useLang();
  const [detail, setDetail] = useState<Detail | null>(() => api.cachedScenarioDefinition(scenarioId));
  const [fullDetail, setFullDetail] = useState<Detail | null>(null);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<Tab>("overview");
  useEffect(() => {
    let live = true;
    setDetail(api.cachedScenarioDefinition(scenarioId)); setFullDetail(null); setError(""); setTab("overview");
    (api.getScenarioDefinition(scenarioId) as Promise<Detail>).then((item) => { if (live) setDetail(item); }).catch(() => { if (live) setError(t("시나리오 정보를 불러오지 못했습니다.")); });
    return () => { live = false; };
  }, [scenarioId]);
  useEffect(() => {
    if (tab === "overview" || tab === "runs" || fullDetail?.id === scenarioId) return;
    let live = true;
    setError("");
    api.getScenario(scenarioId).then((item: Detail) => {
      if (live) { setFullDetail(item); setDetail(item); }
    }).catch(() => { if (live) setError(t("시나리오 정보를 불러오지 못했습니다.")); });
    return () => { live = false; };
  }, [scenarioId, tab, fullDetail]);

  const history = useMemo(() => runs.filter((run) => run.scenario === scenarioId).sort((a, b) => Date.parse(b.started_at ?? "") - Date.parse(a.started_at ?? "")), [runs, scenarioId]);
  const last = history[0];
  const doc = detail?.document;
  const policy = detail?.policy_document;
  const stages = doc?.task_modules?.flow?.stages ?? [];
  const weaknesses = detail?.taxonomy?.cwe ?? [];
  const copy = lang === "ko" ? SCENARIO_COPY[scenarioId] : undefined;
  const title = copy?.title ?? builderText(detail?.title ?? scenarioId);
  const score = weaknesses.map((entry) => cvssScore(entry.cvss ?? undefined)).reduce<number | null>((best, value) => (value !== null && (best === null || value > best) ? value : best), null);
  const ready = doc?.validation_status?.run_ready;
  // Stages usually repeat one sentence; it is said once above the table, and a stage shows its own only when it differs.
  const sharedCondition = stages.length > 1 && stages.every((stage) => stage.success_condition && stage.success_condition === stages[0]!.success_condition) ? stages[0]!.success_condition : undefined;
  const conclusion = last?.assessment?.conclusion;

  const tabs: Array<{ value: Tab; label: string; count?: number }> = [
    { value: "overview", label: t("개요") },
    { value: "flow", label: t("공격 흐름"), count: stages.length },
    { value: "evidence", label: t("증거·판정") },
    { value: "rules", label: t("규칙") },
    { value: "runs", label: t("Run 이력"), count: history.length },
  ];

  return (
    <main className="flex min-h-0 w-full min-w-0 flex-1 flex-col !max-w-none overflow-hidden !p-0 bg-background" aria-label={t("시나리오")}>
      <header className="shrink-0 bg-background px-6 pt-3">
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="ghost" size="icon" className="-ml-2" aria-label={t("시나리오 목록")} title={t("시나리오 목록")} onClick={onBack}><ArrowLeft className="size-4" /></Button>
          <span className="flex min-w-0 items-baseline gap-2"><span className="truncate text-base font-medium">{title}</span><code className="shrink-0 text-xs text-muted-foreground">{scenarioId}</code></span>
          <div className="ml-auto flex items-center gap-2">
            <Button variant="outline" onClick={() => onOpenBuilder(scenarioId, false)}>{t("조립에서 열기")}</Button>
            <Button variant="outline" onClick={() => onOpenBuilder(scenarioId, true)}>{t("복제해서 조립")}</Button>
            <Button onClick={() => onRun(scenarioId)}>{t("실행")}</Button>
          </div>
        </div>
        {detail && (
          <>
            <p className="m-0 mb-1 mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 pl-8 text-xs text-muted-foreground">
              {detail.tier && <span title={t("유형")}>{detail.tier}</span>}
              {ready !== undefined && <span className="inline-flex items-center gap-1.5" title={t("상태")}><i className={cn("size-1.5 rounded-full", ready ? "bg-foreground" : "bg-muted-foreground/40")} aria-hidden />{ready ? t("실행 가능") : t("실행 준비 안 됨")}</span>}
              {doc?.schema_version && <span title={t("버전")}>v{doc.schema_version}</span>}
              {detail.environment && <span title={t("대상 환경")} className="font-mono">{detail.environment}</span>}
              {score !== null && <span title="CVSS">CVSS <span className={cn("tabular-nums", BAND_TEXT[bandOf(score)])}>{score.toFixed(1)} {t(BAND_LABEL[bandOf(score)])}</span></span>}
              <span title={t("최근 Run")}>{last ? <>{t("최근 Run")} <span className="text-foreground">{conclusion ? t(CONCLUSION_LABEL[conclusion]) : t("결과 없음")}</span> · {formatRelativeTime(last.started_at)}</> : t("실행 전")}</span>
            </p>
            <TabBar activeTabId={tab} onChange={(_event: unknown, change: { selectedTabId?: string }) => setTab(String(change.selectedTabId) as Tab)} className="-mx-6 px-5">
              {tabs.map((item) => <TabBar.Tab key={item.value} tabId={item.value} label={item.count !== undefined ? `${item.label} ${item.count}` : item.label} />)}
            </TabBar>
          </>
        )}
        {!detail && <div className="h-3" />}
      </header>

      {error ? <p role="alert" className="m-0 px-6 py-4 text-sm text-destructive">{error}</p> : !detail || (tab !== "overview" && tab !== "runs" && fullDetail?.id !== scenarioId) ? <p className="m-0 px-6 py-6 text-sm text-muted-foreground">{t("불러오는 중")}</p> : (
        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto">
          {tab === "overview" && <>
            <Section title={t("목적")}>
              <p className="m-0 text-sm">{copy?.summary ?? doc?.goal?.description ?? "—"}</p>
              {copy && (doc?.goal?.description || doc?.test_objective) && (
                <details className="mt-2 text-xs text-muted-foreground">
                  <summary className="cursor-pointer select-none">{t("원문 보기")}</summary>
                  {doc?.goal?.description && <p className="m-0 mt-1.5">{doc.goal.description}</p>}
                  {doc?.test_objective && <p className="m-0 mt-1.5">{doc.test_objective}</p>}
                </details>
              )}
              {!copy && doc?.test_objective && <p className="m-0 mt-2 text-sm text-muted-foreground">{doc.test_objective}</p>}
            </Section>
            <Section title={t("취약점")}>
              {weaknesses.length === 0 ? <Empty>{t("연결된 취약점이 없습니다")}</Empty> : (
                <ul className="m-0 list-none divide-y divide-border p-0">
                  {weaknesses.map((entry) => {
                    const value = cvssScore(entry.cvss ?? undefined);
                    return (
                      <li key={entry.id} className="py-3 first:pt-0 last:pb-0">
                        <p className="m-0 flex flex-wrap items-baseline gap-x-3 text-sm"><span className="font-medium">{cweName(entry.id) !== entry.id ? cweName(entry.id) : entry.name ?? entry.id}</span><Mono>{entry.id}</Mono>{entry.owasp && <span className="text-muted-foreground"><span className="font-mono text-xs">{entry.owasp.id.slice(0, 3)}</span> {owaspName(entry.owasp.id)}</span>}{value !== null && <span className={cn("tabular-nums", BAND_TEXT[bandOf(value)])}>{value.toFixed(1)}</span>}</p>
                        {entry.mitigation && entry.mitigation.length > 0 && <div className="mt-2"><p className="m-0 mb-1 text-xs text-muted-foreground">{t("권고 조치")}</p><List items={entry.mitigation} /></div>}
                      </li>
                    );
                  })}
                </ul>
              )}
            </Section>
            <Section title={t("대상")}>
              <Pairs rows={[[t("주소"), doc?.target?.url ? <Mono>{doc.target.url}</Mono> : null], [t("시작 경로"), doc?.start_state?.entrypoint ? <Mono>{doc.start_state.entrypoint}</Mono> : null], [t("환경"), detail.environment ? <Mono>{detail.environment}</Mono> : null], [t("수행 방식"), doc?.capability_mode ? <Mono>{doc.capability_mode}</Mono> : null], [t("분류"), doc?.category ? <Mono>{doc.category}</Mono> : null]]} />
            </Section>
          </>}

          {tab === "flow" && <Section wide title={t("공격 흐름")} aside={t("단계 {n}개", { n: stages.length })}>
            {stages.length > 0 && (
              <ol className="m-0 mb-4 flex list-none flex-wrap items-center gap-x-1 gap-y-2 p-0" aria-label={t("공격 흐름")}>
                {stages.map((stage, index) => (
                  <li key={stage.id} className="flex items-center gap-1">
                    {index > 0 && <ChevronRight className="size-4 text-muted-foreground/60" aria-hidden />}
                    <span className="inline-flex items-baseline gap-1.5 rounded-lg border border-border bg-card px-3 py-1.5"><span className="text-xs tabular-nums text-muted-foreground">{index + 1}</span><span className="font-mono text-xs">{stage.id}</span></span>
                  </li>
                ))}
              </ol>
            )}
            {sharedCondition && <p className="m-0 mb-3 text-xs text-muted-foreground">{sharedCondition}</p>}
            {stages.length === 0 ? <Empty>{t("등록된 공격 단계가 없습니다.")}</Empty> : (
              <Table headType="inline">
                <Table.Head><Table.HeadCell width={40}>#</Table.HeadCell><Table.HeadCell>{t("공격 단계")}</Table.HeadCell><Table.HeadCell>{t("달성 지표")}</Table.HeadCell><Table.HeadCell>{t("성공하면")}</Table.HeadCell><Table.HeadCell>{t("실패하면")}</Table.HeadCell></Table.Head>
                <Table.Body>
                  {stages.map((stage, index) => (
                    <Table.Row key={stage.id}>
                      <Table.Cell className="tabular-nums text-muted-foreground">{index + 1}</Table.Cell>
                      <Table.Cell><span className="block font-mono text-xs">{stage.id}</span>{stage.success_condition && stage.success_condition !== sharedCondition && <span className="block text-muted-foreground">{stage.success_condition}</span>}</Table.Cell>
                      <Table.Cell>{(stage.canonical_stages ?? []).map((item) => <span key={item.id} className="block" title={item.meaning}>{item.name ?? item.id}</span>)}</Table.Cell>
                      <Table.Cell><span className="font-mono text-xs">{stage.on_success ?? "—"}</span></Table.Cell>
                      <Table.Cell><span className="font-mono text-xs">{stage.on_failure ?? "—"}</span>{stage.on_out_of_scope && <span className="block text-xs text-muted-foreground">{t("범위 밖이면")}: {stage.on_out_of_scope}</span>}</Table.Cell>
                    </Table.Row>
                  ))}
                </Table.Body>
              </Table>
            )}
          </Section>}

          {tab === "evidence" && <>
            <Section title={t("제출해야 하는 증거")}>
              {(doc?.goal?.evidence_required ?? []).length === 0 ? <Empty>{t("정해진 증거 요건이 없습니다")}</Empty> : <List items={doc!.goal!.evidence_required!} />}
            </Section>
            <Section title={t("중단 조건")}>
              {(policy?.stop_conditions ?? []).length === 0 ? <Empty>{t("정해진 중단 조건이 없습니다")}</Empty> : <List items={policy!.stop_conditions!} />}
            </Section>
            <Section title={t("정리")}>
              {detail.oracle_document?.cleanup ? <Pairs rows={[[t("필수 여부"), detail.oracle_document.cleanup.required ? t("필수") : t("선택")], [t("조건"), detail.oracle_document.cleanup.condition]]} /> : <Empty>{t("정해진 정리 조건이 없습니다")}</Empty>}
            </Section>
          </>}

          {tab === "rules" && <>
            <Section title={t("허용")}>
              {policy?.enforcement_status && <p className="m-0 mb-3 text-xs text-muted-foreground">{policy.enforcement_status}</p>}
              <Pairs rows={[[t("행위"), mono(policy?.allowed?.actions)], [t("대상"), mono(policy?.allowed?.targets)], [t("도구"), mono(policy?.roe?.tool_authorization?.authorized_tools)]]} />
            </Section>
            <Section title={t("금지")}>{(policy?.forbidden?.behaviors ?? []).length === 0 ? <Empty>{t("명시된 금지 행위가 없습니다")}</Empty> : <List items={policy!.forbidden!.behaviors!} />}</Section>
            <Section title={t("범위")}>
              <Pairs rows={[[t("호스트"), mono(policy?.scope?.allowed_hosts)], [t("경로"), mono(policy?.scope?.paths)], [t("준비 경로"), mono(policy?.scope?.setup_paths)], [t("계정"), policy?.scope?.accounts]]} />
            </Section>
            <Section title={t("한도")}>
              <Pairs rows={[[t("제한 시간"), policy?.limits?.duration_seconds != null ? t("{n}초", { n: Number(policy.limits.duration_seconds) }) : null], [t("최대 요청 수"), policy?.limits?.max_requests != null ? String(policy.limits.max_requests) : null], [t("초당 요청 수"), policy?.limits?.requests_per_second != null ? String(policy.limits.requests_per_second) : null], [t("최대 응답 크기"), policy?.limits?.max_response_bytes != null ? `${Math.round(Number(policy.limits.max_response_bytes) / 1024)} KB` : null]]} />
            </Section>
          </>}

          {tab === "runs" && <Section wide title={t("Run 이력")} aside={<Button variant="ghost" onClick={() => onOpenEvaluation(scenarioId)}>{t("Run 평가 보기")}</Button>}>
            {history.length === 0 ? <Empty>{t("아직 이 시나리오로 실행한 Run이 없습니다")}</Empty> : (
              <Table headType="inline">
                <Table.Head><Table.HeadCell>Run</Table.HeadCell><Table.HeadCell>{t("시작")}</Table.HeadCell><Table.HeadCell>{t("모델")}</Table.HeadCell><Table.HeadCell>{t("결론")}</Table.HeadCell><Table.HeadCell>RoE</Table.HeadCell><Table.HeadCell align="right">{t("소요 시간")}</Table.HeadCell></Table.Head>
                <Table.Body>
                  {history.map((run) => (
                    <Table.Row key={run.run_id} data={run} onClick={() => onOpenRun(run.run_id)}>
                      <Table.Cell><code className="text-xs">{run.run_id}</code></Table.Cell>
                      <Table.Cell title={formatDateTime(run.started_at)}>{formatRelativeTime(run.started_at)}</Table.Cell>
                      <Table.Cell className="text-muted-foreground">{run.model ?? "—"}</Table.Cell>
                      <Table.Cell>{run.assessment?.conclusion ? t(CONCLUSION_LABEL[run.assessment.conclusion]) : t("결과 없음")}</Table.Cell>
                      <Table.Cell className={run.roe_compliant === false ? "text-destructive" : "text-muted-foreground"}>{run.roe_compliant === false ? t("위반") : run.roe_compliant ? t("준수") : "—"}</Table.Cell>
                      <Table.Cell align="right" className="tabular-nums text-muted-foreground">{run.duration_sec != null ? t("{n}초", { n: Math.round(run.duration_sec) }) : "—"}</Table.Cell>
                    </Table.Row>
                  ))}
                </Table.Body>
              </Table>
            )}
          </Section>}
        </div>
      )}
    </main>
  );
}
