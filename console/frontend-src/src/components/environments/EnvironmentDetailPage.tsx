import { useCallback, useEffect, useState, type ReactNode } from "react";
import { ArrowLeft, Download, Pencil, RefreshCw, ShieldCheck, Target, Trash2 } from "@/components/ui/icons";
import { t } from "@/i18n";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { confirm } from "@/components/ui/confirm";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/sonner";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/shadcn/tabs";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "../../api/client";
import { useEnvironment } from "../../app/environment";
import { formatDateTimeWithYear, shortRunId } from "../../utils/format";
import { PAGE_BODY } from "../layout/PageHeader";
import { EnvironmentAudit } from "./EnvironmentAudit";
import { EnvironmentEditDialog } from "./EnvironmentEditDialog";
import { RoePage } from "../roe/RoePage";
import { useBenchmarkEnvironmentData } from "../overview/useBenchmarkEnvironmentData";
import type { BenchmarkKind } from "../benchmark-workers/benchmarkResult";
import {
  APPROVAL_LABEL, APPROVAL_TONE, ASSET_LABEL, BLOCKING, CHECK_LABEL, CHECK_STATUS_LABEL, CHECK_STATUS_TONE, READINESS_LABEL, READINESS_TONE, STAGE_LABEL, STAGE_TONE,
  checkDetail, summarizeHosts, windowText, type EnvironmentDetail, type Readiness, type ReconAsset,
} from "./envModel";

/** The key/value table of Greenbone's detail pages: a muted label column and the value beside it. */
function InfoTable({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <table className="w-full border-collapse text-sm">
      <tbody>
        {rows.filter(([, value]) => value !== null && value !== undefined && value !== "").map(([label, value]) => (
          <tr key={label} className="border-b border-border last:border-b-0">
            <th scope="row" className="w-44 py-2 pr-4 text-left align-top font-normal text-muted-foreground">{label}</th>
            <td className="py-2 align-top break-words">{value}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** A titled block of a detail page (Greenbone's DetailsBlock). */
function Block({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="rounded-lg border border-border bg-card">
      <h3 className="m-0 border-b border-border px-4 py-2.5 text-sm font-semibold">{title}</h3>
      <div className="px-4 py-1">{children}</div>
    </section>
  );
}

const RECON_STATUS: Record<string, { label: string; tone: "info" | "success" | "danger" | "warning" }> = { queued: { label: "대기 중", tone: "info" }, running: { label: "실행 중", tone: "info" }, completed: { label: "완료", tone: "success" }, failed: { label: "실패", tone: "danger" }, model_stopped_without_summary: { label: "요약 없음", tone: "warning" } };

const mono = (value: string) => <span className="font-mono text-xs">{value}</span>;

const RECON_GROUPS = [
  { kind: "ip", label: "IP 주소" },
  { kind: "url", label: "URL" },
  { kind: "other", label: "기타 식별 자산" },
] as const;

function ReconAssets({ assets }: { assets: ReconAsset[] }) {
  return <Block title={t("식별 자산")}>
    <p className="my-2 text-xs text-muted-foreground">{t("recon에서 관측된 식별자와 포트입니다. 발견된 다른 IP는 추가 스캔한 대상이 아닙니다.")}</p>
    {RECON_GROUPS.map(({ kind, label }) => {
      const items = assets.filter((asset) => asset.identity_kind === kind);
      if (!items.length) return null;
      return <section key={kind} className="border-t border-border py-3">
        <h4 className="m-0 mb-2 text-sm font-medium">{t(label)} <span className="tabular-nums text-muted-foreground">{items.length}</span></h4>
        <div className="grid gap-2 md:grid-cols-2">{items.map((asset) => <article key={asset.id} className="min-w-0 rounded-md border border-border bg-background p-3">
          <p className="m-0 break-all font-mono text-xs font-medium">{asset.address}</p>
          {kind === "other" && <p className="mb-0 mt-1 text-xs text-muted-foreground">{asset.source_kind}</p>}
          {asset.ports.length > 0 && <div className="mt-2 flex flex-wrap gap-1.5" aria-label={t("포트")}>
            {asset.ports.map((port) => <Badge key={port.protocol + ":" + port.port} tone={port.observed ? "info" : "neutral"} title={port.observed_in.length ? port.observed_in.join(", ") + " " + t("스캔") : t("요청 포트") }>
              {port.protocol + "/" + port.port}{port.application ? " · " + port.application.toUpperCase() : ""}{port.http_status ? " " + port.http_status : ""}{!port.observed ? " · " + t("요청 포트") : ""}
            </Badge>)}
          </div>}
          {asset.observed_via.length > 0 && <p className="mb-0 mt-2 text-xs text-muted-foreground">{t("관측 근거")}: {asset.observed_via.join(", ")}</p>}
        </article>)}</div>
      </section>;
    })}
  </Block>;
}

/**
 * One registered environment the way Greenbone shows a target: its name and what can be done to it on top, then tabs. "정보" is the record in
 * blocks of key/value tables (the target, the agreed scope, the approval, whom to call, the Runs made against it); "Readiness" is whether it may
 * be tested right now. Editing is a dialog, as in Greenbone.
 */
export function EnvironmentDetailPage({ name, onBack, onOverview, onOpenRun, onDeleted, onDialogOpenChange }: {
  name: string; onBack: () => void; onOverview: () => void; onOpenRun: (runId: string) => void; onDeleted: () => void; onDialogOpenChange?: (open: boolean) => void;
}) {
  const { select, reload } = useEnvironment();
  const [detail, setDetail] = useState<EnvironmentDetail>();
  const [benchmark, setBenchmark] = useState<{ name: string; description?: string; status?: string; benchmark_kind: BenchmarkKind }>();
  const benchmarkData = useBenchmarkEnvironmentData(benchmark?.benchmark_kind ?? null, name);
  const [missing, setMissing] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
  const [tab, setTab] = useState("info");
  const [readiness, setReadiness] = useState<Readiness>();
  const [checking, setChecking] = useState(false);
  const [editing, setEditing] = useState(false);
  const [auditKey, setAuditKey] = useState(0);

  const load = useCallback(async () => {
    try {
      const targets = await api.getEnvironments() as Array<{ name: string; description?: string; status?: string; adapter?: string; benchmark_kind?: BenchmarkKind }>;
      const worker = targets.find((item) => item.name === name && item.adapter === "benchmark-worker" && item.benchmark_kind);
      if (worker?.benchmark_kind) {
        setBenchmark({ ...worker, benchmark_kind: worker.benchmark_kind });
        setMissing(false); setLoadFailed(false);
        return;
      }
      const next = await api.getEnvironment(name) as EnvironmentDetail;
      setDetail(next); setBenchmark(undefined); setMissing(false); setLoadFailed(false);
    } catch (error) {
      if ((error as { status?: number }).status === 404) { setMissing(true); setLoadFailed(false); } else { setLoadFailed(true); setMissing(false); }
    }
  }, [name]);
  const check = useCallback(async () => {
    setChecking(true);
    try { setReadiness(await api.getEnvironmentReadiness(name)); } catch { toast.error(t("준비 상태를 점검하지 못했습니다.")); } finally { setChecking(false); }
  }, [name]);
  useEffect(() => { setDetail(undefined); setBenchmark(undefined); setReadiness(undefined); void load(); }, [load]);
  useEffect(() => {
    // A recon job that is still running is polled, but never while the edit dialog is open: a new snapshot would
    // arrive under the form being filled.
    if (!editing && detail?.recon_job && ["queued", "running"].includes(detail.recon_job.status)) {
      const timer = window.setInterval(() => { void load(); }, 5000);
      return () => window.clearInterval(timer);
    }
  }, [detail?.recon_job?.status, load, editing]);
  useEffect(() => { if (!benchmark && tab === "readiness" && !readiness && !checking) void check(); }, [tab, readiness, checking, check, benchmark]);

  const remove = async () => {
    if (!(await confirm({ title: t("{name} 환경을 삭제할까요?", { name }), description: t("등록만 지웁니다. 이 환경의 Run과 취약점 기록은 그대로 남습니다."), confirmLabel: t("삭제"), destructive: true }))) return;
    try { await api.unregisterEnvironment(name); toast.success(t("{name} 환경을 삭제했습니다.", { name })); reload(); onDeleted(); } catch { toast.error(t("환경을 삭제하지 못했습니다.")); }
  };
  const exportJson = () => {
    if (!detail) return;
    const href = URL.createObjectURL(new Blob([JSON.stringify(detail, null, 2)], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = href; link.download = `${name}-environment.json`; link.click(); URL.revokeObjectURL(href);
  };
  const openEditor = (open: boolean) => { setEditing(open); onDialogOpenChange?.(open); };

  if (benchmark) return <main className="flex-1 overflow-y-auto" aria-label={benchmark.name}>
    <div className={`${PAGE_BODY} gap-4`}>
      <Button type="button" variant="ghost" size="sm" className="-ml-2 self-start text-muted-foreground" onClick={onBack}><ArrowLeft />{t("환경 목록")}</Button>
      <div className="flex flex-wrap items-center gap-3"><h1 className="m-0 min-w-0 truncate text-xl font-semibold">{benchmark.name}</h1><Badge tone={benchmark.status === "active" ? "success" : "neutral"}>{benchmark.status ?? "—"}</Badge>
        <Button type="button" variant="outline" size="sm" className="ml-auto" onClick={() => { select(benchmark.name); onOverview(); }}><Target />{t("이 환경으로 보기")}</Button>
      </div>
      <Tabs value={tab} onValueChange={setTab}>
        <TabsList><TabsTrigger value="info">{t("정보")}</TabsTrigger><TabsTrigger value="roe">RoE</TabsTrigger><TabsTrigger value="audit">{t("변경 이력")}</TabsTrigger><TabsTrigger value="readiness">{t("준비 상태")}</TabsTrigger></TabsList>
        <TabsContent value="info" className="flex max-w-4xl flex-col gap-4">
          <Block title={t("환경")}><InfoTable rows={[[t("이름"), benchmark.name], [t("설명"), benchmark.description ?? ""], [t("주소"), <span key="managed" className="text-muted-foreground">{t("시나리오를 고르면 표시됩니다")}</span>], [t("자산 유형"), t("벤치마크")], [t("실행 방식"), t("worker가 문제별 대상을 준비합니다.")]]} /></Block>
          <Block title={t("대상 범위")}><InfoTable rows={[[t("포함"), <span key="dynamic" className="text-muted-foreground">{t("worker가 선택한 문제의 대상을 실행할 때 준비합니다.")}</span>], [t("제외"), "—"], [t("허용 포트"), "—"], [t("시험 가능 시간"), "—"]]} /></Block>
          <Block title={t("승인")}><InfoTable rows={[[t("상태"), "—"], [t("승인자"), "—"], [t("유효 기간"), "—"]]} /><div className="border-t border-border py-3"><Button type="button" variant="outline" size="sm" onClick={() => setTab("roe")}><ShieldCheck />{t("이 환경의 RoE 관리")}</Button></div></Block>
          <Block title={`${t("비상 연락처")} (0)`}><p className="m-0 py-3 text-sm text-muted-foreground">{t("등록된 연락처가 없습니다.")}</p></Block>
          <Block title={`${t("이 환경의 Run")} (${benchmarkData.runs.length})`}><ul className="m-0 flex list-none flex-wrap gap-x-2 gap-y-1 p-0 py-2.5 text-sm">{benchmarkData.runs.slice(0, 15).map((run, index) => <li key={run.run_id} className="flex items-center gap-2">{index > 0 && <span className="text-muted-foreground" aria-hidden>|</span>}<button type="button" className="border-0 bg-transparent p-0 text-sm text-primary shadow-none hover:underline" onClick={() => onOpenRun(run.run_id)}>{run.scenario ?? shortRunId(run.run_id)}</button></li>)}</ul></Block>
        </TabsContent>
        <TabsContent value="roe" className="max-w-[1480px]"><RoePage environmentId={benchmark.name} embedded /></TabsContent>
        <TabsContent value="audit" className="max-w-4xl"><Block title={t("변경 이력")}><p className="m-0 py-3 text-sm text-muted-foreground">{t("이 환경의 변경 이력은 제공되지 않습니다.")}</p></Block></TabsContent>
        <TabsContent value="readiness" className="max-w-4xl"><Block title={t("준비 상태")}><InfoTable rows={[[t("상태"), benchmark.status ?? "—"], [t("문제"), String(benchmarkData.tasks?.length ?? "—")]]} /></Block></TabsContent>
      </Tabs>
    </div>
  </main>;
  if (loadFailed) return <main className="flex-1 overflow-y-auto"><div className={`${PAGE_BODY} gap-4`}><Button type="button" variant="ghost" size="sm" className="self-start" onClick={onBack}><ArrowLeft />{t("환경 목록")}</Button><p className="m-0 text-sm text-muted-foreground">{t("환경 정보를 불러오지 못했습니다. 서버 연결을 확인하세요.")}</p><Button type="button" variant="outline" size="sm" className="self-start" onClick={() => { setLoadFailed(false); void load(); }}>{t("다시 시도")}</Button></div></main>;
  if (missing) return <main className="flex-1 overflow-y-auto"><div className={`${PAGE_BODY} gap-4`}><Button type="button" variant="ghost" size="sm" className="self-start" onClick={onBack}><ArrowLeft />{t("환경 목록")}</Button><p className="m-0 text-sm text-muted-foreground">{t("이 이름으로 등록된 환경이 없습니다.")}</p></div></main>;
  if (!detail) return <main className="flex-1 overflow-y-auto"><div className={`${PAGE_BODY} gap-4`}><Skeleton className="h-10 w-72" /><Skeleton className="h-64 w-full rounded-lg" /></div></main>;

  const approval = detail.approval;
  const scope = detail.scope;
  return (
    <main className="flex-1 overflow-y-auto" aria-label={detail.name}>
      <div className={`${PAGE_BODY} gap-4`}>
        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" variant="ghost" size="sm" className="-ml-2 text-muted-foreground" onClick={onBack}><ArrowLeft />{t("환경 목록")}</Button>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="m-0 min-w-0 truncate text-xl font-semibold">{detail.name}</h1>
          <Badge tone={STAGE_TONE[detail.stage]}>{t(STAGE_LABEL[detail.stage])}</Badge>
          <Badge tone={APPROVAL_TONE[approval.state]}>{t(APPROVAL_LABEL[approval.state])}</Badge>
          <Badge tone={READINESS_TONE[detail.readiness.state]}>{t(READINESS_LABEL[detail.readiness.state])}</Badge>
          <span className="ml-auto flex items-center gap-1">
            <Button type="button" variant="outline" size="sm" onClick={() => { select(detail.name); onOverview(); }}><Target />{t("이 환경으로 보기")}</Button>
            <Button type="button" variant="outline" size="icon" aria-label={t("편집")} onClick={() => openEditor(true)}><Pencil /></Button>
            <Button type="button" variant="outline" size="icon" aria-label={t("내보내기")} onClick={exportJson}><Download /></Button>
            <Button type="button" variant="outline" size="icon" aria-label={t("삭제")} className="text-destructive hover:text-destructive" onClick={() => void remove()}><Trash2 /></Button>
          </span>
        </div>

        <Tabs value={tab} onValueChange={setTab}>
          <TabsList>
            <TabsTrigger value="info">{t("정보")}</TabsTrigger>
            <TabsTrigger value="roe">RoE</TabsTrigger>
            <TabsTrigger value="audit">{t("변경 이력")}</TabsTrigger>
            <TabsTrigger value="readiness">{t("준비 상태")}{detail.readiness.blocking.length > 0 && <span className="ml-1.5 tabular-nums text-destructive">{detail.readiness.blocking.length}</span>}</TabsTrigger>
          </TabsList>

          <TabsContent value="info" className="flex max-w-4xl flex-col gap-4">
            <Block title={t("환경")}>
              <InfoTable rows={[
                [t("이름"), detail.name], [t("고객 / 테넌트"), detail.tenant], [t("주소"), mono(detail.base_url)], [t("자산 유형"), t(ASSET_LABEL[detail.asset_type] ?? detail.asset_type)],
                [t("단계"), t(STAGE_LABEL[detail.stage])], [t("설명"), detail.description],
                [t("태그"), detail.tags.length ? <span className="flex flex-wrap gap-1">{detail.tags.map((tag) => <Badge key={tag} tone="neutral">{tag}</Badge>)}</span> : ""],
                [t("등록"), formatDateTimeWithYear(detail.created_at)], [t("수정"), detail.updated_at ? formatDateTimeWithYear(detail.updated_at) : ""],
              ]} />
            </Block>
            {detail.recon_job && (
              <Block title={t("자동 recon")}>
                <InfoTable rows={[
                  [t("상태"), <Badge key="status" tone={(RECON_STATUS[detail.recon_job.status] ?? RECON_STATUS.failed).tone}>{t((RECON_STATUS[detail.recon_job.status] ?? RECON_STATUS.failed).label)}</Badge>],
                  [t("모델"), `${detail.recon_job.provider} · ${detail.recon_job.model}`],
                  [t("대상"), mono(detail.recon_job.target)],
                  [t("해석된 IP"), detail.recon_job.seed_ip ? mono(detail.recon_job.seed_ip) : ""],
                  [t("스캔 횟수"), detail.recon_job.scan_count !== undefined ? String(detail.recon_job.scan_count) : ""],
                  [t("결과 요약"), detail.recon_job.summary ? <details key="summary"><summary className="cursor-pointer text-primary">{t("요약 보기")}</summary><div className="mt-2 whitespace-pre-wrap text-xs leading-relaxed">{detail.recon_job.summary}</div></details> : ""],
                  [t("오류"), detail.recon_job.error],
                ]} />
              </Block>
            )}
            {detail.recon_assets && detail.recon_assets.length > 0 && <ReconAssets assets={detail.recon_assets} />}
            <Block title={t("대상 범위")}>
              <InfoTable rows={[
                [t("포함"), scope.allowed.length ? mono(summarizeHosts(scope.allowed)) : <span className="text-muted-foreground">{t("합의된 범위가 없습니다")}</span>],
                [t("제외"), detail.excluded_hosts.length ? mono(summarizeHosts(detail.excluded_hosts)) : ""],
                [t("최대 호스트 수"), scope.allowed.length ? String(scope.host_count ?? 0) : ""],
                [t("허용 포트"), scope.ports ? <>{mono(scope.ports)} <span className="text-muted-foreground">({t("{n}개", { n: scope.port_count ?? 0 })})</span></> : <span className="text-muted-foreground">{t("제한 없음")}</span>],
                [t("시험 가능 시간"), windowText(scope.window) || <span className="text-muted-foreground">{t("제한 없음")}</span>],
                [t("메모"), scope.notes],
              ]} />
            </Block>
            <Block title={t("승인")}>
              <InfoTable rows={[
                [t("상태"), <Badge key="state" tone={APPROVAL_TONE[approval.state]}>{t(APPROVAL_LABEL[approval.state])}</Badge>],
                [t("승인자"), approval.approved_by], [t("승인일"), approval.approved_at?.slice(0, 10)],
                [t("유효 기간"), approval.valid_from || approval.valid_until ? `${approval.valid_from?.slice(0, 10) || "…"} ~ ${approval.valid_until?.slice(0, 10) || "…"}` : ""],
                [t("근거"), approval.reference],
              ]} />
              <div className="border-t border-border py-3">
                <Button type="button" variant="outline" size="sm" onClick={() => setTab("roe")}><ShieldCheck />{t("이 환경의 RoE 관리")}</Button>
              </div>
            </Block>
            <Block title={`${t("비상 연락처")} (${detail.contacts.length})`}>
              {detail.contacts.length === 0 ? <p className="m-0 py-3 text-sm text-muted-foreground">{t("등록된 연락처가 없습니다.")}</p> : (
                <Table>
                  <TableHeader><TableRow><TableHead>{t("이름")}</TableHead><TableHead>{t("역할")}</TableHead><TableHead>{t("이메일")}</TableHead><TableHead>{t("전화")}</TableHead></TableRow></TableHeader>
                  <TableBody>{detail.contacts.map((contact, index) => <TableRow key={index}><TableCell>{contact.name}</TableCell><TableCell>{contact.role}</TableCell><TableCell>{contact.email}</TableCell><TableCell>{contact.phone}</TableCell></TableRow>)}</TableBody>
                </Table>
              )}
            </Block>
            {detail.runs.length > 0 && (
              <Block title={`${t("이 환경의 Run")} (${detail.runs.length})`}>
                <ul className="m-0 flex list-none flex-wrap gap-x-2 gap-y-1 p-0 py-2.5 text-sm">
                  {detail.runs.map((run, index) => (
                    <li key={run.run_id} className="flex items-center gap-2">
                      {index > 0 && <span className="text-muted-foreground" aria-hidden>|</span>}
                      <button type="button" className="border-0 bg-transparent p-0 text-sm text-primary shadow-none hover:underline" onClick={() => onOpenRun(run.run_id)}>{run.scenario ?? shortRunId(run.run_id)}</button>
                    </li>
                  ))}
                </ul>
              </Block>
            )}
          </TabsContent>

          <TabsContent value="roe" className="max-w-[1480px]"><RoePage environmentId={detail.name} embedded /></TabsContent>

          <TabsContent value="audit" className="max-w-5xl"><EnvironmentAudit key={auditKey} name={detail.name} /></TabsContent>

          <TabsContent value="readiness" className="flex max-w-4xl flex-col gap-3">
            <div className="flex flex-wrap items-center gap-3">
              {readiness ? <Badge tone={READINESS_TONE[readiness.state]}>{t(READINESS_LABEL[readiness.state])}</Badge> : <Skeleton className="h-5 w-16" />}
              {readiness && <span className="text-xs text-muted-foreground">{t("점검")} {formatDateTimeWithYear(readiness.checked_at)}</span>}
              <Button type="button" variant="outline" size="sm" className="ml-auto" disabled={checking} onClick={() => void check()}><RefreshCw className={checking ? "animate-spin" : undefined} />{t("다시 점검")}</Button>
            </div>
            <div className="overflow-hidden rounded-lg border border-border bg-card">
              <Table>
                <TableHeader><TableRow><TableHead className="w-24">{t("결과")}</TableHead><TableHead className="w-48">{t("점검 항목")}</TableHead><TableHead>{t("내용")}</TableHead></TableRow></TableHeader>
                <TableBody>
                  {(readiness?.checks ?? []).map((item) => (
                    <TableRow key={item.id}>
                      <TableCell><Badge tone={CHECK_STATUS_TONE[item.status]}>{t(CHECK_STATUS_LABEL[item.status])}</Badge></TableCell>
                      <TableCell className="font-medium">{t(CHECK_LABEL[item.id] ?? item.id)}{item.status === "fail" && BLOCKING.includes(item.id) && <span className="ml-2 text-xs font-normal text-destructive">{t("시작 불가")}</span>}</TableCell>
                      <TableCell className="text-muted-foreground">{checkDetail(item)}</TableCell>
                    </TableRow>
                  ))}
                  {!readiness && <TableRow><TableCell colSpan={3} className="py-6 text-center text-muted-foreground">{t("점검 중…")}</TableCell></TableRow>}
                </TableBody>
              </Table>
            </div>
            {readiness && readiness.blocking.length > 0 && <div><Button type="button" size="sm" onClick={() => openEditor(true)}><Pencil />{t("범위와 승인 편집")}</Button></div>}
          </TabsContent>
        </Tabs>
      </div>
      <EnvironmentEditDialog detail={detail} open={editing} onOpenChange={openEditor} onSaved={(next) => { setDetail(next); setReadiness(undefined); setAuditKey((value) => value + 1); reload(); }} />
    </main>
  );
}
