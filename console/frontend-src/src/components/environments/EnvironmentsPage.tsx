import { useEffect, useMemo, useState } from "react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Skeleton } from "@/components/ui/skeleton";
import { MoreHorizontal } from "@/components/ui/icons";
import { Badge } from "@/components/ui/badge";
import { confirm } from "@/components/ui/confirm";
import { toast } from "@/components/ui/sonner";
import { api } from "../../api/client";
import { useEnvironment } from "../../app/environment";
import { rangeQuery, useTimeRange } from "../../lib/timeRange";
import { PAGE_BODY, SEARCH_WIDTH, Toolbar, listCount } from "../layout/PageHeader";
import { Blankslate } from "../ui/blankslate";
import { Button, Dropdown, Menu, Message, Search, Table } from "@/components/ui/kit";
import { ShareBar } from "../overview/ShareBar";
import { formatRelativeTime } from "../../utils/format";
import type { EnvironmentTarget } from "../run-start/useRunForm";
import { RegisterEnvironmentDialog } from "./RegisterEnvironmentDialog";
import type { EnvironmentFindings } from "../overview/findingsFeed";
import { APPROVAL_LABEL, APPROVAL_TONE, ASSET_LABEL, READINESS_LABEL, READINESS_TONE, STAGE_LABEL, STAGE_TONE, readinessReasons, readinessWords, type ApprovalState, type CheckStatus, type ReadinessState, type Scope, type Stage } from "./envModel";

type Row = { environment: string; data: EnvironmentFindings | null; failed: boolean };
type SortKey = "name" | "stage" | "status" | "open" | "roe" | "last";
type Sort = { key: SortKey; dir: "asc" | "desc" };
const STATUS_ORDER = { active: 0, pending: 1, disabled: 2 } as const;
/** A column opens in the direction a reader wants first: names A to Z, the figures biggest (or latest) first. */
const FIRST_DIR: Record<SortKey, "asc" | "desc"> = { name: "asc", stage: "asc", status: "asc", open: "desc", roe: "desc", last: "desc" };
type Target = EnvironmentTarget & { registered?: boolean; logical_environment?: string; stage?: Stage; scope?: Scope; approval?: { state: ApprovalState; valid_until?: string }; readiness?: { state: ReadinessState; failed: number; warned: number; blocking: string[]; checks?: { id: string; status: CheckStatus }[] } };

/** Every target environment on one table, so moving between them starts from where each one stands. Opening a row selects it. */
export function EnvironmentsPage({ onOpen, onOpenDetail, onRegisterOpenChange }: { onOpen: () => void; onOpenDetail: (name: string) => void; onRegisterOpenChange?: (open: boolean) => void }) {
  const { environments, environment, select, reload } = useEnvironment();
  const [rows, setRows] = useState<Record<string, Row>>({});
  const [targets, setTargets] = useState<Record<string, Target>>({});
  // Until the targets have answered once, every row would read "managed" and "checking": the table waits for them as a placeholder instead.
  const [targetsReady, setTargetsReady] = useState(false);
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "pending" | "disabled">("all");
  const [registering, setRegistering] = useState(false);
  const [sort, setSort] = useState<Sort>({ key: "name", dir: "asc" });
  const range = useTimeRange();

  useEffect(() => {
    let stale = false;
    api.getEnvironments().then((items: Target[]) => {
      const workers = new Set(items.filter((item) => item.adapter === "benchmark-worker").flatMap((item) => [item.name, item.logical_environment].filter((name): name is string => Boolean(name))));
      for (const name of environments ?? []) {
        if (workers.has(name)) continue;
        api.getEnvironmentFindings(name, { patch_id: "none", ...rangeQuery(range) })
          .then((data: EnvironmentFindings) => { if (!stale) setRows((current) => ({ ...current, [name]: { environment: name, data, failed: false } })); })
          .catch(() => { if (!stale) setRows((current) => ({ ...current, [name]: { environment: name, data: null, failed: true } })); });
      }
    }).catch(() => undefined);
    return () => { stale = true; };
  }, [environments, range]);

  useEffect(() => {
    let stale = false;
    const load = () => api.getEnvironments()
      .then((list: Target[]) => { if (!stale) { setTargets(Object.fromEntries(list.flatMap((item) => [
        [item.name, item] as const,
        ...(item.logical_environment ? [[item.logical_environment, item] as const] : []),
      ]))); setTargetsReady(true); } })
      .catch(() => { if (!stale) { setTargets({}); setTargetsReady(true); } });
    void load();
    const timer = window.setInterval(() => { void load(); }, 5000);
    return () => { stale = true; window.clearInterval(timer); };
  }, [environments]);

  const statusCount = (status: "active" | "pending" | "disabled") => (environments ?? []).filter((name) => (targets[name]?.status ?? "pending") === status).length;
  // Legacy findings may use `juice_shop` while the coordinator inventory names its
  // single target differently. Reuse that target's metadata for display only.
  const singleCoordinatorTarget = useMemo(() => {
    const values = Object.values(targets);
    return values.length === 1 && values[0].adapter === "coordinator" ? values[0] : undefined;
  }, [targets]);
  const shown = useMemo(() => (environments ?? []).filter((name) => {
    const target = targets[name];
    const matchesQuery = name.toLowerCase().includes(query.trim().toLowerCase())
      || target?.base_url?.toLowerCase().includes(query.trim().toLowerCase())
      || target?.tenant?.toLowerCase().includes(query.trim().toLowerCase())
      || target?.tags?.some((tag) => tag.toLowerCase().includes(query.trim().toLowerCase()));
    return matchesQuery && (statusFilter === "all" || (target?.status ?? "pending") === statusFilter);
  }), [environments, query, statusFilter, targets]);
  const of = (name: string) => targets[name] ?? singleCoordinatorTarget;
  const sorted = useMemo(() => {
    const value = (name: string): string | number => {
      const data = rows[name]?.data;
      switch (sort.key) {
        case "name": return name.toLowerCase();
        case "stage": return of(name)?.stage ?? "~";
        case "status": return STATUS_ORDER[(of(name)?.status ?? "pending") as keyof typeof STATUS_ORDER] ?? 1;
        case "open": return data ? data.counts.open : -1;
        case "roe": return data && data.roe.evaluated > 0 ? data.roe.violations / data.roe.evaluated : -1;
        case "last": return lastRunOf(data);
      }
    };
    const sign = sort.dir === "asc" ? 1 : -1;
    return [...shown].sort((a, b) => { const x = value(a); const y = value(b); return (x < y ? -1 : x > y ? 1 : a.localeCompare(b)) * sign; });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shown, sort, rows, targets, singleCoordinatorTarget]);
  const sortBy = (key: SortKey) => setSort((current) => (current.key === key ? { key, dir: current.dir === "asc" ? "desc" : "asc" } : { key, dir: FIRST_DIR[key] }));
  const head = (key: SortKey) => ({ sortKey: key, sortDir: sort.key === key ? sort.dir : ("none" as const), onSort: () => sortBy(key) });
  const open = (name: string) => { select(name); onOpen(); };
  // A column that is empty for every environment shown is not drawn: an empty column is a blank band with a heading.
  const cols = useMemo(() => {
    const of = (name: string) => targets[name] ?? singleCoordinatorTarget;
    return { approval: shown.some((name) => { const approval = of(name)?.approval; return approval != null && approval.state !== "draft"; }), readiness: shown.some((name) => of(name)?.readiness), scope: shown.some((name) => of(name)?.registered && (of(name)?.scope?.allowed.length ?? 0) > 0) };
  }, [shown, targets, singleCoordinatorTarget]);
  const forget = async (name: string) => {
    if (!(await confirm({ title: t("{name} 환경을 삭제할까요?", { name }), description: t("등록만 지웁니다. 이 환경의 Run과 취약점 기록은 그대로 남습니다."), confirmLabel: t("삭제"), destructive: true }))) return;
    try {
      await api.unregisterEnvironment(name);
      toast.success(t("{name} 환경을 삭제했습니다.", { name }));
      reload();
    } catch {
      toast.error(t("환경을 삭제하지 못했습니다."));
    }
  };

  const waiting = environments == null || !targetsReady;
  const tabs: Array<{ value: typeof statusFilter; label: string; count: number }> = [
    { value: "all", label: t("전체"), count: environments?.length ?? 0 },
    { value: "active", label: t("정상"), count: statusCount("active") },
    { value: "pending", label: t("확인 중"), count: statusCount("pending") },
    { value: "disabled", label: t("중지·연결 불가"), count: statusCount("disabled") },
  ];

  return (
    <main className="flex-1 overflow-y-auto" aria-label={t("환경")}>
      <div className={`${PAGE_BODY} gap-3`}>
        <Toolbar
          filter={{ label: t("연결 상태"), value: statusFilter, onChange: setStatusFilter, options: tabs.map((tab) => ({ value: tab.value, label: tab.label, count: waiting ? undefined : tab.count })) }}
          count={waiting ? null : listCount(shown.length, environments?.length ?? 0)}
          actions={<Button appearance="primary" label={t("환경 등록")} onClick={() => { setRegistering(true); onRegisterOpenChange?.(true); }} />}
        >
          <Search inline value={query} onChange={(_event: unknown, change: { value: string }) => setQuery(change.value)} placeholder={t("검색")} style={{ width: SEARCH_WIDTH, flex: "none" }} />
        </Toolbar>
        <RegisterEnvironmentDialog open={registering} onOpenChange={(open) => { setRegistering(open); onRegisterOpenChange?.(open); }} onRegistered={(name) => { reload(); select(name); onOpenDetail(name); }} />
        {waiting ? (
          <div className="overflow-hidden rounded-lg border border-border" aria-busy="true">
            {Array.from({ length: 5 }, (_, index) => (
              <div key={index} className="flex h-12 items-center gap-8 border-t border-border px-4 first:border-t-0">
                <Skeleton className="h-4 w-36" /><Skeleton className="h-4 w-14" /><Skeleton className="h-4 w-20" /><Skeleton className="ml-auto h-4 w-10" /><Skeleton className="h-4 w-12" />
              </div>
            ))}
          </div>
        ) : (
          <>
          <Table stripeRows headType="inline" className="[&_td]:py-1.5">
            <Table.Head>
              <Table.HeadCell {...head("name")}>{t("환경")}</Table.HeadCell>
              <Table.HeadCell {...head("stage")}>{t("단계")}</Table.HeadCell>
              {cols.approval && <Table.HeadCell>{t("승인")}</Table.HeadCell>}
              {cols.readiness && <Table.HeadCell>{t("준비 상태")}</Table.HeadCell>}
              {cols.scope && <Table.HeadCell className="hidden xl:table-cell">{t("대상 범위")}</Table.HeadCell>}
              <Table.HeadCell align="right" {...head("open")}>{t("확인된 취약점")}</Table.HeadCell>
              <Table.HeadCell align="right" {...head("roe")}>{t("RoE 위반")}</Table.HeadCell>
              <Table.HeadCell><span className="sr-only">{t("작업")}</span></Table.HeadCell>
            </Table.Head>
            <Table.Body>
              {sorted.map((name) => environmentRow({ name, cols, target: targets[name] ?? singleCoordinatorTarget, row: rows[name], current: name === environment, onOpen: () => open(name), onDetail: () => onOpenDetail(name), onForget: () => void forget(name) }))}
            </Table.Body>
          </Table>
          {shown.length === 0 && (
            <Blankslate
              title={(environments ?? []).length === 0 ? t("등록된 환경이 없습니다") : statusFilter !== "all" ? t("이 상태의 환경이 없습니다") : t("검색 결과가 없습니다")}
              description={(environments ?? []).length === 0 ? t("환경 등록으로 대상 주소를 추가하세요.") : undefined}
            />
          )}
          </>
        )}
      </div>
    </main>
  );
}

function environmentRow({ name, cols, target, row, current, onOpen, onDetail, onForget }: { name: string; cols: { approval: boolean; readiness: boolean; scope: boolean }; target?: Target; row?: Row; current: boolean; onOpen: () => void; onDetail: () => void; onForget: () => void }) {
  const data = row?.data;
  const status = target?.status ?? "pending";
  const statusLabel = target?.status_kind === "connectivity"
    ? status === "active" ? t("연결 가능") : status === "pending" ? t("확인 중") : t("연결 불가")
    : status === "active" ? t("실행 중") : status === "pending" ? t("확인 중") : t("중지됨");
  const assetType = t(ASSET_LABEL[target?.asset_type ?? ""] ?? target?.asset_type ?? (target?.adapter === "coordinator" ? "기타" : "—"));
  const registered = Boolean(target?.registered);
  const scope = target?.scope;
  // A registered environment opens its detail page; one the Coordinator manages has none, so a row opens its overview.
  const activate = registered || target?.adapter === "benchmark-worker" ? onDetail : onOpen;
  const nowrap = { whiteSpace: "nowrap" as const };
  const lastRun = lastRunOf(data);
  const meta = [target?.tenant, target?.base_url, assetType !== "—" ? assetType : null].filter(Boolean).join(" · ");
  return (
    <Table.Row key={name} data={name} className="group/row" onClick={activate}>
      <Table.Cell className="max-w-[20rem]">
        <div className="min-w-0">
          <span className="flex items-center gap-2">
            <span className="font-medium underline-offset-4 group-hover/row:underline">{name}</span>
            {current && <Badge tone="brand">{t("현재")}</Badge>}
            <span className="inline-flex items-center gap-1.5 whitespace-nowrap text-muted-foreground">
              <i className={cn("size-2.5 shrink-0 rounded-full", status === "active" ? "bg-chart-green" : status === "pending" ? "bg-chart-blue" : "bg-muted-foreground/40")} aria-hidden />
              {statusLabel}
            </span>
          </span>
          <span className="flex gap-1.5 text-muted-foreground" title={meta}>
            <span className="shrink-0 whitespace-nowrap tabular-nums">{!row ? "…" : lastRun ? `${formatRelativeTime(`${lastRun}T23:59:59Z`)} · ${t("도달 {n}", { n: data?.objective?.reached ?? 0 })}` : t("Run 없음")}</span>
            {meta && <span className="truncate">· {meta}</span>}
          </span>
        </div>
      </Table.Cell>
      <Table.Cell style={nowrap}>
        {target?.stage ? <Badge tone={STAGE_TONE[target.stage]}>{t(STAGE_LABEL[target.stage])}</Badge> : <Badge tone="neutral" title={t("Coordinator가 관리하는 대상입니다. 승인과 범위는 직접 등록한 환경에만 둡니다.")}>{t("관리형")}</Badge>}
        {registered && <span className="ml-1.5 hidden xl:inline"><Badge tone="neutral" title={t("이 환경에는 연동된 컨트롤러가 없습니다. Gateway가 트래픽을 관찰해 간접적으로만 정보를 얻습니다.")}>{t("간접 관찰")}</Badge></span>}
      </Table.Cell>

      {cols.approval && <Table.Cell style={nowrap}>{target?.approval && target.approval.state !== "draft" ? <><Badge tone={APPROVAL_TONE[target.approval.state]}>{t(APPROVAL_LABEL[target.approval.state])}</Badge>{target.approval.valid_until && <span style={{ display: "block", opacity: 0.7 }}>~ {target.approval.valid_until.slice(0, 10)}</span>}</> : null}</Table.Cell>}
      {cols.readiness && <Table.Cell style={nowrap}>
        {target?.readiness ? (() => {
          const words = readinessWords(target.readiness.state, readinessReasons(target.readiness));
          return <Badge tone={READINESS_TONE[target.readiness.state]} title={words.title || undefined}>{words.text}</Badge>;
        })() : null}
      </Table.Cell>}
      {cols.scope && <Table.Cell style={nowrap} className="hidden xl:table-cell">
        {registered ? (scope?.allowed.length ? `${t("{h}개 호스트", { h: scope.host_count ?? 0 })}${scope.ports ? ` · ${scope.ports}` : ""}` : t("합의된 범위 없음")) : null}
      </Table.Cell>}
      <Table.Cell align="right" style={nowrap}>
        {!row ? <Skeleton className="ml-auto h-4 w-6" aria-busy="true" /> : data ? <span className={cn("tabular-nums", data.counts.open > 0 ? "font-medium text-destructive" : "text-muted-foreground")}>{data.counts.open}</span> : "—"}
      </Table.Cell>
      <Table.Cell align="right" style={nowrap}>
        {!row ? <Skeleton className="ml-auto h-4 w-20" aria-busy="true" /> : data ? (
          <span className="inline-flex items-center justify-end gap-2">
            <ShareBar share={data.roe.evaluated > 0 ? data.roe.violations / data.roe.evaluated : null} tone="bg-chart-red" className="w-14" />
            <span className={cn("min-w-12 text-right tabular-nums", data.roe.violations > 0 ? "font-medium text-destructive" : "text-muted-foreground")}>{data.roe.violations}/{data.roe.evaluated}</span>
          </span>
        ) : row.failed ? t("불러오기 실패") : "—"}
      </Table.Cell>
      <Table.Cell style={nowrap}>
        {registered && (
          <span onClick={(event) => event.stopPropagation()}>
            <Dropdown toggle={<Button appearance="subtle" icon={<MoreHorizontal className="size-4" />} aria-label={`${name} ${t("작업")}`} title={t("작업")} className="size-8 min-w-0 p-0" />}>
              <Menu>
                <Menu.Item onClick={onDetail}>{t("설정")}</Menu.Item>
                <Menu.Divider />
                <Menu.Item onClick={onForget}>{t("삭제")}</Menu.Item>
              </Menu>
            </Dropdown>
          </span>
        )}
      </Table.Cell>
    </Table.Row>
  );
}

/** The date of the latest Run an environment has (from the daily feed), or "" when it has none. */
function lastRunOf(data?: EnvironmentFindings | null): string {
  return data?.daily?.reduce((latest, day) => (day.date > latest ? day.date : latest), "") ?? "";
}
