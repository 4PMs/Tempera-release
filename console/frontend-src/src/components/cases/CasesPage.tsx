import { useEffect, useMemo, useState } from "react";
import { t } from "@/i18n";
import { api } from "../../api/client";
import { FacetSelect } from "@/components/ui/facet-select";
import { Time } from "@/components/ui/time";
import { cn } from "@/lib/utils";
import { Message, Paginator, Search, Table, TabBar, WaitSpinner } from "@/components/ui/kit";
import { SEVERITY_LABEL } from "../attack/caseMeta";
import { ALERTS_CHANGED_EVENT } from "../alerts/useAlerts";
import { SEVERITY_ORDER } from "../alerts/alertFeed";
import { SeverityBadge } from "../alerts/SeverityBadge";
import { PAGE_BODY } from "../layout/PageHeader";
import { CASE_STATUS_LABEL, STATUS_ORDER, type Case } from "./caseFeed";

const PAGE_SIZE = 25;

/** Every case: status tabs with counts, a search and a severity filter above the Table. Opening one goes to its page. */
export function CasesPage({ onOpen }: { onOpen: (caseId: string) => void }) {
  const [cases, setCases] = useState<Case[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("all");
  const [severities, setSeverities] = useState<Set<string>>(new Set());
  const [page, setPage] = useState(1);

  useEffect(() => {
    let stale = false;
    const load = () => api.getCases().then((body: { cases: Case[] }) => { if (!stale) { setCases(body.cases); setFailed(false); } }).catch(() => { if (!stale) setFailed(true); });
    void load();
    window.addEventListener(ALERTS_CHANGED_EVENT, load);
    return () => { stale = true; window.removeEventListener(ALERTS_CHANGED_EVENT, load); };
  }, []);
  useEffect(() => { setPage(1); }, [query, status, severities]);

  const needle = query.trim().toLowerCase();
  const data = useMemo(
    () => (cases ?? []).filter((item) => (status === "all" || item.status === status) && (severities.size === 0 || severities.has(item.severity)) && (!needle || `${item.title} ${item.created_by}`.toLowerCase().includes(needle))),
    [cases, status, severities, needle],
  );
  const severityOptions = SEVERITY_ORDER.map((value) => ({ value, label: t(SEVERITY_LABEL[value]), count: (cases ?? []).filter((item) => item.severity === value).length }));
  const pages = Math.max(1, Math.ceil(data.length / PAGE_SIZE));
  const at = Math.min(page, pages);
  const shown = data.slice((at - 1) * PAGE_SIZE, at * PAGE_SIZE);
  const nowrap = { whiteSpace: "nowrap" as const };

  return (
    <main className="flex-1 overflow-y-auto" aria-label={t("경고 메모")}>
      <div className={cn(PAGE_BODY, "gap-3")}>
        <TabBar activeTabId={status} onChange={(_event: unknown, change: { selectedTabId?: string }) => setStatus(String(change.selectedTabId))}>
          <TabBar.Tab tabId="all" label={`${t("전체")} ${(cases ?? []).length}`} />
          {STATUS_ORDER.map((value) => <TabBar.Tab key={value} tabId={value} label={`${t(CASE_STATUS_LABEL[value])} ${(cases ?? []).filter((item) => item.status === value).length}`} />)}
        </TabBar>
        <div className="flex flex-wrap items-center gap-2">
          <Search inline value={query} onChange={(_event: unknown, change: { value: string }) => setQuery(change.value)} placeholder={t("경고 메모 검색")} style={{ width: 260, flex: "none" }} />
          <FacetSelect label={t("심각도")} options={severityOptions} selected={severities} onChange={setSeverities} />
        </div>

        {cases == null && !failed ? <WaitSpinner size="large" />
          : failed ? <Message type="error">{t("경고 메모를 불러오지 못했습니다.")}</Message>
          : data.length === 0 ? <Message type="info">{(cases ?? []).length === 0 ? t("경고 메모가 없습니다.") : t("조건에 맞는 경고 메모가 없습니다.")}</Message>
          : (
            <>
              <Table stripeRows headType="inline">
                <Table.Head>
                  <Table.HeadCell>{t("이름")}</Table.HeadCell>
                  <Table.HeadCell>{t("상태")}</Table.HeadCell>
                  <Table.HeadCell>{t("심각도")}</Table.HeadCell>
                  <Table.HeadCell align="right">{t("실행경고")}</Table.HeadCell>
                  <Table.HeadCell>{t("만든 사람")}</Table.HeadCell>
                  <Table.HeadCell>{t("갱신")}</Table.HeadCell>
                </Table.Head>
                <Table.Body>
                  {shown.map((item) => (
                    <Table.Row key={item.case_id} data={item} onClick={() => onOpen(item.case_id)}>
                      <Table.Cell>{item.title}</Table.Cell>
                      <Table.Cell style={nowrap}>{t(CASE_STATUS_LABEL[item.status])}</Table.Cell>
                      <Table.Cell style={nowrap}><SeverityBadge severity={item.severity} /></Table.Cell>
                      <Table.Cell align="right" style={nowrap}>{item.alert_count ?? item.alert_ids.length}</Table.Cell>
                      <Table.Cell style={nowrap}>{item.created_by}</Table.Cell>
                      <Table.Cell style={nowrap}><Time value={item.updated_at} /></Table.Cell>
                    </Table.Row>
                  ))}
                </Table.Body>
              </Table>
              {pages > 1 && <Paginator current={at} totalPages={pages} onChange={(_event: unknown, change: { page: number }) => setPage(change.page)} />}
            </>
          )}
      </div>
    </main>
  );
}
