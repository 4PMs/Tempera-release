import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, ExternalLink, RefreshCw, ShieldAlert, TrendingUp } from "@/components/ui/icons";
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell } from "recharts";
import { api, type KevEntry } from "@/api/client";
import { PAGE_BODY } from "@/components/layout/PageHeader";
import { t } from "@/i18n";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Card } from "@/components/ui/card";
import { FacetSelect, type FacetOption } from "@/components/ui/facet-select";
import { Button as KitButton, Message, Paginator, Search as KitSearch, Table as KitTable, WaitSpinner } from "@/components/ui/kit";
import { KpiCard } from "@/components/ui/kpi-card";
import { SparkAreaChart } from "@/components/ui/tremor/SparkChart";
import { cn } from "@/lib/utils";
import { toast } from "@/components/ui/sonner";

// ── types ──────────────────────────────────────────────────────────────────────

type Stats = {
  total: number;
  new_7d: number;
  new_30d: number;
  ransomware_count: number;
  overdue_count: number;
  monthly_counts: { month: string; count: number }[];
  overdue_monthly?: { month: string; count: number }[];
  last_updated: string | null;
  catalog_version: string | null;
};

const PAGE_SIZE = 50;

// ── helpers ────────────────────────────────────────────────────────────────────

function daysUntilDue(dueDateStr: string | null): number | null {
  if (!dueDateStr) return null;
  return Math.floor((new Date(dueDateStr).getTime() - Date.now()) / 86_400_000);
}

function fmtDate(dateStr: string | null | undefined): string {
  if (!dateStr) return "—";
  return new Date(dateStr).toLocaleDateString("ko-KR", { year: "numeric", month: "2-digit", day: "2-digit" });
}

const shortMonth = (month: string) => `${month.slice(2, 4)}.${month.slice(5, 7)}`;
const percent = (part: number, whole: number) => `${((part / Math.max(whole, 1)) * 100).toFixed(1)}%`;

// ── top row ────────────────────────────────────────────────────────────────────

/** Entries added per month; the current month carries the accent, the rest stay neutral. */
function TrendCard({ data, lastUpdated, onRefresh, refreshing }: { data: { month: string; count: number }[]; lastUpdated: string | null; onRefresh: () => void; refreshing: boolean }) {
  return (
    <Card className="flex flex-col items-stretch gap-2 px-5 py-4">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs text-muted-foreground">{t("월별 KEV (12개월)")}</span>
        <div className="flex items-center gap-2">
          {lastUpdated && <span className="text-xs tabular-nums text-muted-foreground">{t("마지막 갱신 {time}", { time: new Date(lastUpdated).toLocaleString("ko-KR", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }) })}</span>}
          <Button variant="ghost" size="sm" onClick={onRefresh} disabled={refreshing} className="h-6 gap-1 px-2 text-xs">
            <RefreshCw className={cn("size-3", refreshing && "animate-spin")} />
            {t("갱신")}
          </Button>
        </div>
      </div>
      {data.length === 0 ? (
        <div className="flex h-[112px] items-center justify-center text-xs text-muted-foreground">{t("데이터 없음")}</div>
      ) : (
        <div className="h-[112px] w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ top: 4, right: 0, bottom: 0, left: 0 }}>
              <XAxis dataKey="month" tick={{ fontSize: 11, fill: "var(--muted-foreground)" }} tickLine={false} axisLine={false} tickFormatter={shortMonth} interval={0} />
              <YAxis hide domain={[0, "dataMax"]} />
              <Tooltip cursor={{ fill: "var(--muted)", opacity: 0.4 }} contentStyle={{ fontSize: 12, border: "1px solid var(--border)", background: "var(--card)", borderRadius: 8 }} labelFormatter={(month: string) => shortMonth(month)} formatter={(value: number) => [value.toLocaleString(), t("추가")]} />
              <Bar dataKey="count" radius={[3, 3, 0, 0]} minPointSize={2}>
                {data.map((_, index) => (
                  <Cell key={index} fill={index === data.length - 1 ? "var(--primary)" : "var(--muted-foreground)"} fillOpacity={index === data.length - 1 ? 1 : 0.35} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </Card>
  );
}

// ── table ──────────────────────────────────────────────────────────────────────

/** The date, and how far it is: only a missed date is red. */
function DueDateCell({ due }: { due: string | null }) {
  if (!due) return <span className="text-muted-foreground">—</span>;
  const days = daysUntilDue(due);
  if (days === null) return <span>{fmtDate(due)}</span>;
  if (days < 0) {
    return (
      <span className="tabular-nums">
        {fmtDate(due)} <span className="text-xs font-medium text-destructive">{t("{n}일 초과", { n: Math.abs(days) })}</span>
      </span>
    );
  }
  return (
    <span className="tabular-nums">
      {fmtDate(due)} {days <= 14 && <span className="text-xs text-muted-foreground">{days === 0 ? t("오늘 마감") : t("{n}일 남음", { n: days })}</span>}
    </span>
  );
}

function Label({ children }: { children: string }) {
  return <p className="mb-1 text-xs font-medium text-muted-foreground">{children}</p>;
}

function EntryDetail({ entry }: { entry: KevEntry }) {
  return (
    <KitTable.Row>
      {/* The expansion control adds one utility column before the six data columns. */}
      <KitTable.Cell colSpan={7}>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {entry.short_description && (
            <div className="sm:col-span-2 lg:col-span-3">
              <Label>{t("취약점 설명")}</Label>
              <p className="text-sm leading-relaxed">{entry.short_description}</p>
            </div>
          )}
          {entry.required_action && (
            <div className="sm:col-span-2 lg:col-span-3">
              <Label>{t("필요 조치")}</Label>
              <p className="text-sm leading-relaxed">{entry.required_action}</p>
            </div>
          )}
          <div>
            <Label>{t("출처")}</Label>
            <p className="text-sm">{entry.source}</p>
          </div>
          {entry.cwes.length > 0 && (
            <div>
              <Label>CWE</Label>
              <div className="flex flex-wrap gap-1">
                {entry.cwes.map((c) => <span key={c} className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs">{c}</span>)}
              </div>
            </div>
          )}
          {entry.notes && (
            <div>
              <Label>{t("참고")}</Label>
              <p className="text-xs text-muted-foreground">{entry.notes}</p>
            </div>
          )}
        </div>
        <div className="mt-3 flex gap-2">
          <Button variant="outline" size="sm" className="h-7 gap-1.5 text-xs" asChild>
            <a href={`https://nvd.nist.gov/vuln/detail/${entry.cve_id}`} target="_blank" rel="noreferrer">
              <ExternalLink className="size-3" />
              NVD
            </a>
          </Button>
        </div>
      </KitTable.Cell>
    </KitTable.Row>
  );
}

function kevRow(entry: KevEntry) {
  const nowrap = { whiteSpace: "nowrap" as const };
  return (
    <KitTable.Row key={entry.cve_id} data={entry} expansionRow={<EntryDetail entry={entry} />}>
      <KitTable.Cell className="font-mono" style={{ ...nowrap, fontWeight: 600 }}>{entry.cve_id}</KitTable.Cell>
      <KitTable.Cell>
        <div style={{ minWidth: 200 }}>
          <span style={{ display: "block", fontWeight: 600 }}>{entry.vendor}</span>
          <span style={{ display: "block", opacity: 0.7 }}>{entry.product}</span>
        </div>
      </KitTable.Cell>
      <KitTable.Cell><div style={{ maxWidth: 560, display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden" }} title={entry.vuln_name}>{entry.vuln_name}</div></KitTable.Cell>
      <KitTable.Cell style={{ ...nowrap, fontVariantNumeric: "tabular-nums" }}>{fmtDate(entry.date_added)}</KitTable.Cell>
      <KitTable.Cell style={nowrap}><DueDateCell due={entry.due_date} /></KitTable.Cell>
      <KitTable.Cell style={{ ...nowrap, fontWeight: 600 }}>{entry.ransomware_use === "Known" ? t("확인됨") : ""}</KitTable.Cell>
    </KitTable.Row>
  );
}

// ── page ───────────────────────────────────────────────────────────────────────

export function ThreatPulsePage() {
  const [stats, setStats] = useState<Stats | null>(null);
  const [vendors, setVendors] = useState<{ value: string; count: number }[]>([]);
  const [entries, setEntries] = useState<KevEntry[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [search, setSearch] = useState("");
  const [selectedVendors, setSelectedVendors] = useState<Set<string>>(new Set());
  const [ransomwareOnly, setRansomwareOnly] = useState(false);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fetchEntries = useCallback(
    async (s: string, vs: Set<string>, ro: boolean, off: number) => {
      setLoading(true);
      setError(null);
      try {
        const vendor = vs.size === 1 ? Array.from(vs)[0] : undefined;
        const result = await api.getKevEntries({ search: s || undefined, vendor, ransomware_only: ro || undefined, offset: off, limit: PAGE_SIZE });
        setEntries(result.items);
        setTotal(result.total);
        setOffset(off);
      } catch {
        setError(t("데이터를 불러오지 못했습니다."));
      } finally {
        setLoading(false);
      }
    },
    [],
  );

  useEffect(() => {
    void api.getKevStats().then(setStats).catch(() => undefined);
    void api.getKevVendors().then(setVendors).catch(() => undefined);
    void fetchEntries("", new Set(), false, 0);
  }, [fetchEntries]);

  const handleSearch = () => void fetchEntries(search, selectedVendors, ransomwareOnly, 0);

  const handleVendorChange = (next: Set<string>) => {
    setSelectedVendors(next);
    void fetchEntries(search, next, ransomwareOnly, 0);
  };

  const handleRansomwareToggle = () => {
    const next = !ransomwareOnly;
    setRansomwareOnly(next);
    void fetchEntries(search, selectedVendors, next, 0);
  };

  const handleReset = () => {
    setSearch("");
    setSelectedVendors(new Set());
    setRansomwareOnly(false);
    void fetchEntries("", new Set(), false, 0);
  };

  const handleRefresh = async () => {
    setRefreshing(true);
    try {
      await api.refreshKev();
      const [newStats, newVendors] = await Promise.all([api.getKevStats(), api.getKevVendors()]);
      setStats(newStats);
      setVendors(newVendors);
      await fetchEntries(search, selectedVendors, ransomwareOnly, 0);
      toast.success(t("KEV 목록을 갱신했습니다."));
    } catch (error) {
      toast.error(error instanceof Error ? error.message : t("KEV 목록을 갱신하지 못했습니다."));
    } finally {
      setRefreshing(false);
    }
  };

  // The catalog's size at the end of each month: the total, counted back by what each later month added.
  const totalTrend = (() => {
    if (!stats) return [];
    let running = stats.total;
    const out = [...stats.monthly_counts].reverse().map((point) => { const row = { month: point.month, count: running }; running -= point.count; return row; });
    return out.reverse();
  })();
  const pageCount = Math.ceil(total / PAGE_SIZE);
  const currentPage = Math.floor(offset / PAGE_SIZE);
  const filtersActive = search !== "" || selectedVendors.size > 0 || ransomwareOnly;
  const goTo = (page: number) => void fetchEntries(search, selectedVendors, ransomwareOnly, page * PAGE_SIZE);
  const vendorOptions: FacetOption[] = vendors.map((v) => ({ value: v.value, label: v.value, count: v.count }));

  return (
    <main className="flex min-h-0 flex-1 flex-col overflow-y-auto" aria-label={t("보안 위협 정보")}>
      <div className={`${PAGE_BODY} gap-4`}>

        {/* ── figures and the monthly trend ── */}
        <div className="grid gap-4 md:grid-cols-3 xl:grid-cols-[repeat(3,minmax(0,1fr))_minmax(0,2fr)]">
          {!stats ? (
            [0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-32 rounded-lg" />)
          ) : (
            <>
              <KpiCard label={t("전체 KEV")} icon={ShieldAlert} value={stats.total.toLocaleString()} detail={stats.catalog_version ? t("카탈로그 {version}", { version: stats.catalog_version }) : undefined}>
                {totalTrend.length >= 2 && <SparkAreaChart data={totalTrend} index="month" categories={["count"]} colors={["blue"]} className="h-10 w-full" />}
              </KpiCard>
              <KpiCard label={t("신규 (7일)")} icon={TrendingUp} value={stats.new_7d.toLocaleString()} detail={t("최근 30일 {n}건", { n: stats.new_30d.toLocaleString() })}>
                {stats.monthly_counts.length >= 2 && <SparkAreaChart data={stats.monthly_counts} index="month" categories={["count"]} colors={["blue"]} className="h-10 w-full" />}
              </KpiCard>
              <KpiCard label={t("조치 기한 초과")} icon={AlertTriangle} value={stats.overdue_count.toLocaleString()} detail={t("전체의 {pct}", { pct: percent(stats.overdue_count, stats.total) })} tone={stats.overdue_count > 0 ? "problem" : undefined}>
                {(stats.overdue_monthly?.length ?? 0) >= 2 && <SparkAreaChart data={stats.overdue_monthly!} index="month" categories={["count"]} colors={["red"]} className="h-10 w-full" />}
              </KpiCard>
              <div className="md:col-span-3 xl:col-span-1">
                <TrendCard data={stats.monthly_counts} lastUpdated={stats.last_updated} onRefresh={handleRefresh} refreshing={refreshing} />
              </div>
            </>
          )}
        </div>

        {/* ── filter bar ── */}
        <div className="flex flex-wrap items-center gap-2">
          <KitSearch inline value={search} onChange={(_event: unknown, change: { value: string }) => setSearch(change.value)} onKeyDown={(event: React.KeyboardEvent) => event.key === "Enter" && handleSearch()} placeholder={t("CVE, 벤더, 제품")} style={{ width: 300, flex: "none" }} />
          {vendorOptions.length > 0 && <FacetSelect label={t("벤더")} options={vendorOptions} selected={selectedVendors} onChange={handleVendorChange} />}
          <KitButton appearance={ransomwareOnly ? "primary" : "secondary"} aria-pressed={ransomwareOnly} label={stats ? `${t("랜섬웨어")} ${stats.ransomware_count.toLocaleString()}` : t("랜섬웨어")} onClick={handleRansomwareToggle} />
          {filtersActive && <KitButton appearance="subtle" label={t("필터 해제")} onClick={handleReset} />}
          <span className="ml-auto text-xs tabular-nums text-muted-foreground" role="status">{t("{n}건", { n: total.toLocaleString() })}</span>
        </div>

        {/* ── table ── */}
        {error ? <Message type="error">{error}</Message>
          : loading && entries.length === 0 ? <WaitSpinner size="large" />
          : entries.length === 0 ? <Message type="info">{t("조건에 맞는 항목이 없습니다")}</Message>
          : (
            <div style={{ opacity: loading ? 0.5 : 1, pointerEvents: loading ? "none" : undefined }}>
              <KitTable className="expansion-focus-table" stripeRows headType="inline" rowExpansion="single">
                <KitTable.Head>
                  <KitTable.HeadCell>{t("CVE")}</KitTable.HeadCell>
                  <KitTable.HeadCell>{t("벤더 / 제품")}</KitTable.HeadCell>
                  <KitTable.HeadCell>{t("취약점명")}</KitTable.HeadCell>
                  <KitTable.HeadCell>{t("등록일")}</KitTable.HeadCell>
                  <KitTable.HeadCell>{t("조치 기한")}</KitTable.HeadCell>
                  <KitTable.HeadCell>{t("랜섬웨어 사용")}</KitTable.HeadCell>
                </KitTable.Head>
                <KitTable.Body>
                  {entries.map(kevRow)}
                </KitTable.Body>
              </KitTable>
              {pageCount > 1 && <div className="mt-3"><Paginator current={currentPage + 1} totalPages={pageCount} onChange={(_event: unknown, change: { page: number }) => goTo(change.page - 1)} /></div>}
            </div>
          )}
      </div>
    </main>
  );
}
