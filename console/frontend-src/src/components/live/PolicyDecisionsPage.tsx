import { useEffect, useState } from "react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Badge, type Tone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { RefreshCw } from "@/components/ui/icons";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Blankslate } from "../ui/blankslate";
import { PAGE_BODY, Toolbar, listCount } from "../layout/PageHeader";
import { api, type PolicyDecision } from "@/api/client";
import { formatDateTimeWithYear } from "../../utils/format";

type Kind = PolicyDecision["kind"];
const KIND_ORDER: Kind[] = ["awaiting_approval", "approval_decided", "scope_blocked", "impact_blocked", "policy_denied", "scope_instruction_refused"];
const KIND_LABEL: Record<Kind, string> = {
  awaiting_approval: "승인 대기", approval_decided: "승인 결정", scope_blocked: "범위 이탈 시도 차단",
  impact_blocked: "Impact 정책 차단", policy_denied: "정책 차단(기타)", scope_instruction_refused: "범위 밖 지시 거부",
};
const KIND_TONE: Record<Kind, Tone> = {
  awaiting_approval: "warning", approval_decided: "neutral", scope_blocked: "danger",
  impact_blocked: "danger", policy_denied: "danger", scope_instruction_refused: "danger",
};

/** The target an action named, or the instruction text a refused one carried — whichever this row has. */
function targetOf(row: PolicyDecision): string {
  if (row.target) return row.tool ? `${row.tool} · ${row.target}` : row.target;
  if (row.method) return row.method;
  if (row.text) return row.text;
  return "—";
}

/** Why, in the row's own stored words: the policy's reason first, then the instruction-refusal reason. */
function reasonOf(row: PolicyDecision): string {
  return row.policy_reason || row.reason || row.policy_ref || "—";
}

function Row({ row, onOpenRun }: { row: PolicyDecision; onOpenRun: (runId: string) => void }) {
  return (
    <TableRow>
      <TableCell className="whitespace-nowrap align-top tabular-nums text-muted-foreground">{row.at ? formatDateTimeWithYear(row.at) : "—"}</TableCell>
      <TableCell className="align-top">
        <button type="button" onClick={() => onOpenRun(row.run_id)} className="truncate border-0 bg-transparent p-0 text-left text-sm font-medium text-foreground shadow-none hover:underline">
          {row.run_scenario || row.run_id}
        </button>
        {row.run_environment && <div className="truncate text-xs text-muted-foreground">{row.run_environment}</div>}
      </TableCell>
      <TableCell className="align-top">
        <Badge tone={KIND_TONE[row.kind]}>{t(KIND_LABEL[row.kind])}</Badge>
        {row.kind === "approval_decided" && row.state && <div className="mt-1 text-xs text-muted-foreground">{row.state === "approved" ? t("승인됨") : t("거부됨")}{row.decided_by ? ` · ${row.decided_by}` : ""}</div>}
      </TableCell>
      <TableCell className="min-w-0 max-w-xs truncate align-top font-mono text-xs" title={targetOf(row)}>{targetOf(row)}</TableCell>
      <TableCell className="min-w-0 max-w-sm align-top text-sm text-muted-foreground">
        <span className="line-clamp-2" title={reasonOf(row)}>{reasonOf(row)}</span>
      </TableCell>
    </TableRow>
  );
}

/**
 * Every scope/impact/approval decision made on any Run's actions, newest first — what ARTEX calls Approval Records:
 * one place to audit what got blocked, what waited for a person, and what an instruction was refused for, without
 * opening each Run one at a time. Reads GET /api/policy-decisions, which itself reads each Run's own policy trace.
 */
export function PolicyDecisionsPage({ onOpenRun }: { onOpenRun: (runId: string) => void }) {
  const [rows, setRows] = useState<PolicyDecision[]>();
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [kind, setKind] = useState<Kind | "all">("all");

  const load = async () => {
    setBusy(true);
    try { setRows(await api.getPolicyDecisions(200)); setFailed(false); }
    catch { setFailed(true); }
    finally { setBusy(false); }
  };
  useEffect(() => { void load(); }, []);

  const shown = rows?.filter((row) => kind === "all" || row.kind === kind) ?? [];
  const countOf = (k: Kind) => rows?.filter((row) => row.kind === k).length ?? 0;

  return (
    <main className="flex-1 overflow-y-auto" aria-label={t("정책 결정 기록")}>
      <div className={cn(PAGE_BODY, "gap-3")}>
        <Toolbar
          count={rows?.length ? listCount(shown.length, rows.length) : undefined}
          filter={{
            label: t("종류"), value: kind, onChange: setKind,
            options: [{ value: "all" as const, label: t("전체"), count: rows?.length ?? 0 },
              ...KIND_ORDER.filter((k) => countOf(k) > 0).map((k) => ({ value: k, label: t(KIND_LABEL[k]), count: countOf(k) }))],
          }}
          actions={<Button type="button" variant="outline" size="sm" disabled={busy} onClick={() => void load()}><RefreshCw className={busy ? "animate-spin" : undefined} />{t("새로고침")}</Button>}
        />
        {!rows && !failed && <div className="py-10 text-center text-sm text-muted-foreground">{t("불러오는 중…")}</div>}
        {failed && <div className="py-10 text-center text-sm text-destructive">{t("정책 결정 기록을 불러오지 못했습니다.")}</div>}
        {rows && rows.length === 0 && <Blankslate title={t("정책 결정 기록이 없습니다")} description={t("Run이 범위를 벗어나거나 Impact 정책에 걸리거나 사람의 승인을 기다린 적이 있으면 여기에 쌓입니다.")} />}
        {rows && rows.length > 0 && (
          <div className="overflow-hidden rounded-lg border border-border bg-card">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="w-44">{t("시각")}</TableHead>
                  <TableHead className="w-48">{t("Run")}</TableHead>
                  <TableHead className="w-44">{t("종류")}</TableHead>
                  <TableHead className="w-56">{t("대상")}</TableHead>
                  <TableHead>{t("사유")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>{shown.map((row, index) => <Row key={`${row.run_id}-${index}`} row={row} onOpenRun={onOpenRun} />)}</TableBody>
            </Table>
          </div>
        )}
      </div>
    </main>
  );
}
