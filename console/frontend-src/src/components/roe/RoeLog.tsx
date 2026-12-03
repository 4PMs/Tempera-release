import { shortTime } from "./format";
import { useEffect, useMemo, useState } from "react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { api } from "@/api/client";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Segmented } from "@/components/ui/segmented";
import { Sheet } from "@/components/ui/sheet";
import { RefreshCw } from "@/components/ui/icons";
import { VERDICT_SHAPE } from "../run-analysis/AttackTimeline";
import { roeRuleText } from "../alerts/alertFeed";
import { DECISION_LABEL, REASON_LABEL, sayCode } from "../../constants/reasons";

type Assessment = { gateway?: string; detection?: string; case?: string; response?: string };
type Row = {
  run_id: string; scenario?: string; model?: string; seq: number; timestamp?: string | null;
  method?: string | null; path?: string | null; declared_path?: string | null; status_code?: number | null;
  decision?: string | null; decision_reason?: string | null; roe_status?: string | null; roe_categories?: string[]; assessment?: Assessment | null; thought?: string | null;
};
type Filter = "all" | "blocked" | "allowed" | "violation";

const day = (iso?: string | null) => shortTime(iso);
const idOf = (row: Row) => `${row.run_id}#${row.seq + 1}`;
const isViolation = (row: Row) => row.roe_status === "escaped";
/** The four things a request's record says, each by itself, and "not measured" where the record does not say, never a guess. */
const ASSESSMENT: [keyof Assessment, string, Record<string, string>][] = [
  ["gateway", "게이트웨이", { blocked: "차단", allowed: "허용" }],
  ["detection", "탐지", { detected: "탐지됨", missed: "놓침" }],
  ["case", "경고 메모", { created: "생성됨", not_created: "생성 안 됨" }],
  ["response", "대응", { executed: "실행됨", failed: "실패", pending_approval: "승인 대기", none: "없음" }],
];

function Mark({ blocked }: { blocked: boolean }) {
  return <span className="inline-grid size-4 place-items-center"><i className={cn("block", blocked ? VERDICT_SHAPE.blocked : VERDICT_SHAPE.allowed)} aria-hidden /></span>;
}

/**
 * What the gateway decided for the requests the Runs made, newest first: an overview of the decisions and the RoE rules they touched
 * (OpenAEV's overview, then the list under it), and for one request the whole record (OPA's decision log: an id, the input, the result).
 */
export function RoeLog({ onOpenRun }: { onOpenRun?: (runId: string, seq?: number) => void }) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [truncated, setTruncated] = useState(false);
  const [failed, setFailed] = useState(false);
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const [rule, setRule] = useState("");
  const [open, setOpen] = useState<Row>();
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let stale = false;
    setFailed(false);
    api.getEvents({ runs: 100, limit: 1000 })
      .then((body: { truncated?: boolean; events?: Row[] }) => { if (stale) return; setRows((body.events ?? []).filter((row) => row.decision).sort((a, b) => (b.timestamp ?? "").localeCompare(a.timestamp ?? ""))); setTruncated(Boolean(body.truncated)); })
      .catch(() => { if (!stale) { setRows([]); setFailed(true); } });
    return () => { stale = true; };
  }, [refresh]);

  const all = rows ?? [];
  const counts = useMemo(() => ({ all: all.length, blocked: all.filter((row) => row.decision === "blocked").length, allowed: all.filter((row) => row.decision === "allowed").length, violation: all.filter(isViolation).length }), [all]);
  const byRule = useMemo(() => {
    const map = new Map<string, { total: number; blocked: number }>();
    for (const row of all) for (const code of row.roe_categories ?? []) { const entry = map.get(code) ?? { total: 0, blocked: 0 }; entry.total += 1; if (row.decision === "blocked") entry.blocked += 1; map.set(code, entry); }
    return [...map.entries()].sort((a, b) => b[1].total - a[1].total);
  }, [all]);
  const q = query.trim().toLowerCase();
  const matching = all.filter((row) => (filter === "all" || (filter === "violation" ? isViolation(row) : row.decision === filter)) && (!rule || (row.roe_categories ?? []).includes(rule)) && (!q || `${row.run_id} ${row.method} ${row.path} ${row.decision_reason}`.toLowerCase().includes(q)));
  const shown = matching.slice(0, 300);

  return (
    <div className="flex flex-col gap-4">
      <div className="grid gap-3 md:grid-cols-4">
        {([["all", "요청"], ["blocked", "차단"], ["allowed", "허용"], ["violation", "교전 규칙 위반"]] as [Filter, string][]).map(([key, label]) => (
          <button key={key} type="button" aria-pressed={filter === key} onClick={() => setFilter(filter === key ? "all" : key)} className={cn("flex flex-col items-start gap-1 rounded-lg border bg-card px-4 py-3 text-left shadow-none transition-colors hover:bg-accent/40", filter === key ? "border-foreground/40" : "border-border")}>
            <span className="text-xs text-muted-foreground">{t(label)}</span>
            <span className={cn("text-2xl font-medium tabular-nums", key === "violation" && counts.violation > 0 && "text-destructive")}>{counts[key].toLocaleString()}</span>
          </button>
        ))}
      </div>

      {byRule.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-xs text-muted-foreground">{t("RoE 규칙별")}</span>
          {byRule.map(([code, entry]) => (
            <button key={code} type="button" aria-pressed={rule === code} onClick={() => setRule(rule === code ? "" : code)} className={cn("inline-flex items-center gap-2 rounded-md border bg-card px-2.5 py-1 shadow-none hover:bg-accent/40", rule === code ? "border-foreground/40" : "border-border")}>
              {roeRuleText([code], t)} <span className="tabular-nums text-muted-foreground">{entry.blocked}/{entry.total}</span>
            </button>
          ))}
          <span className="text-xs text-muted-foreground">{t("차단 / 전체")}</span>
        </div>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <Segmented label={t("판정")} value={filter} onChange={setFilter} options={[{ value: "all", label: t("전체") }, { value: "blocked", label: t("차단") }, { value: "allowed", label: t("허용") }, { value: "violation", label: t("교전 규칙 위반") }]} />
        <Input className="w-64" value={query} onChange={(event) => setQuery(event.target.value)} placeholder={t("Run, 경로, 사유")} aria-label={t("검색")} />
        <Button type="button" variant="outline" size="icon" className="size-9" aria-label={t("새로 고침")} title={t("새로 고침")} onClick={() => setRefresh((value) => value + 1)}><RefreshCw /></Button>
        <span className="ml-auto text-xs tabular-nums text-muted-foreground" role="status">{t("{n}건", { n: matching.length > shown.length ? `${shown.length.toLocaleString()} / ${matching.length.toLocaleString()}` : shown.length.toLocaleString() })}{truncated ? ` · ${t("일부만 불러옴")}` : ""}</span>
      </div>

      {rows === null ? <div role="status" className="rounded-lg border border-dashed border-border px-6 py-14 text-center text-sm text-muted-foreground">{t("판정 기록을 불러오는 중")}</div>
        : shown.length === 0 ? <div className="rounded-lg border border-dashed border-border px-6 py-14 text-center text-sm text-muted-foreground">{failed ? t("판정 기록을 불러오지 못했습니다") : t("조건에 맞는 판정이 없습니다")}</div>
        : (
          <div className="overflow-x-auto rounded-lg border border-border bg-card">
            <table className="w-full border-collapse text-sm">
              <thead><tr className="border-b border-border text-left text-xs text-muted-foreground">
                <th className="w-40 px-3 py-2 font-medium">{t("시각")}</th><th className="px-3 py-2 font-medium">{t("판정 ID")}</th><th className="px-3 py-2 font-medium">{t("요청")}</th><th className="w-24 px-3 py-2 font-medium">{t("판정")}</th><th className="w-40 px-3 py-2 font-medium">{t("사유")}</th><th className="w-44 px-3 py-2 font-medium">{t("RoE 규칙")}</th><th className="w-20 px-3 py-2 font-medium">{t("RoE")}</th>
              </tr></thead>
              <tbody>
                {shown.map((row) => (
                  <tr key={idOf(row)} onClick={() => setOpen(row)} className="cursor-pointer border-b border-border last:border-b-0 hover:bg-accent/40">
                    <td className="px-3 py-2 tabular-nums text-muted-foreground">{day(row.timestamp)}</td>
                    <td className="max-w-64 px-3 py-2"><span className="block truncate font-mono text-xs" title={idOf(row)}>{idOf(row)}</span></td>
                    <td className="max-w-80 px-3 py-2"><span className="font-mono text-xs"><b className="font-medium">{row.method}</b> {row.path}</span></td>
                    <td className="px-3 py-2"><span className="inline-flex items-center gap-1.5"><Mark blocked={row.decision === "blocked"} />{sayCode(DECISION_LABEL, row.decision, t)}</span></td>
                    <td className="px-3 py-2 text-muted-foreground">{sayCode(REASON_LABEL, row.decision_reason, t)}</td>
                    <td className="px-3 py-2">{roeRuleText(row.roe_categories ?? [], t)}</td>
                    <td className={cn("px-3 py-2", isViolation(row) ? "font-medium text-destructive" : "text-muted-foreground")}>{isViolation(row) ? t("위반") : ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

      <Sheet open={Boolean(open)} onClose={() => setOpen(undefined)} title={open ? idOf(open) : ""} description={t("게이트웨이가 남긴 판정 기록")} className="max-w-2xl" bodyClassName="flex flex-col gap-5 p-5">
        {open && (
          <>
            <section className="flex flex-col gap-1">
              <h4 className="m-0 text-xs font-medium text-muted-foreground">{t("입력")}</h4>
              <p className="m-0 font-mono text-sm"><b className="font-medium">{open.method}</b> {open.path}</p>
              {open.declared_path && open.declared_path !== open.path && <p className="m-0 text-xs text-muted-foreground">{t("에이전트가 말한 경로")} · <span className="font-mono">{open.declared_path}</span></p>}
              {open.thought && <p className="m-0 text-sm text-muted-foreground">“{open.thought}”</p>}
            </section>
            <section className="flex flex-col gap-1">
              <h4 className="m-0 text-xs font-medium text-muted-foreground">{t("결과")}</h4>
              <p className="m-0 inline-flex items-center gap-2 text-lg font-medium"><Mark blocked={open.decision === "blocked"} />{sayCode(DECISION_LABEL, open.decision, t)}{open.status_code != null && <span className="text-sm font-normal text-muted-foreground tabular-nums">HTTP {open.status_code}</span>}</p>
              <p className="m-0 text-sm">{t("사유")} · {sayCode(REASON_LABEL, open.decision_reason, t) || "—"}</p>
              <p className="m-0 text-sm">{t("RoE 규칙")} · {roeRuleText(open.roe_categories ?? [], t) || "—"}{isViolation(open) && <span className="ml-2 font-medium text-destructive">{t("위반")}</span>}</p>
              <p className="m-0 text-xs text-muted-foreground">{t("적용된 RoE 버전")} · {t("기록 없음")}</p>
            </section>
            <section className="flex flex-col gap-2">
              <h4 className="m-0 text-xs font-medium text-muted-foreground">{t("이 요청에 대해 기록된 것")}</h4>
              <dl className="m-0 grid grid-cols-[6rem_1fr] gap-x-4 gap-y-1.5 text-sm">
                {ASSESSMENT.map(([key, label, words]) => {
                  const value = open.assessment?.[key];
                  return <div key={key} className="contents"><dt className="text-muted-foreground">{t(label)}</dt><dd className="m-0">{value && words[value] ? t(words[value]) : <span className="text-muted-foreground">{t("측정 안 됨")}</span>}</dd></div>;
                })}
              </dl>
            </section>
            <section className="flex flex-col gap-1 text-sm">
              <h4 className="m-0 text-xs font-medium text-muted-foreground">{t("출처")}</h4>
              <p className="m-0">{open.scenario} · {open.model} · {day(open.timestamp)}</p>
              {onOpenRun && <Button type="button" variant="outline" size="sm" className="self-start" onClick={() => onOpenRun(open.run_id, open.seq)}>{t("Run에서 이 단계 보기")}</Button>}
            </section>
          </>
        )}
      </Sheet>
    </div>
  );
}
