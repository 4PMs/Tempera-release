import { useCallback, useEffect, useState } from "react";
import { Minus, Plus, RefreshCw, ShieldAlert, ShieldCheck } from "@/components/ui/icons";
import { t } from "@/i18n";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "../../api/client";
import { formatDateTimeWithYear } from "../../utils/format";
import { ACTION_LABEL, ACTION_TONE, describeChange, summarize, type AuditEntry, type AuditVerdict } from "./auditModel";

const PAGE = 50;

/** Everything done to this environment and by whom, newest first (the audit trail of backend/audit.py). Opening a row shows what each field was and became. */
export function EnvironmentAudit({ name }: { name: string }) {
  const [entries, setEntries] = useState<AuditEntry[]>();
  const [next, setNext] = useState<number | null>(null);
  const [verdict, setVerdict] = useState<AuditVerdict>();
  const [open, setOpen] = useState<number>();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  const load = useCallback(async (before?: number) => {
    try {
      const page = await api.getAudit({ entity_type: "environment", entity_id: name, limit: PAGE, ...(before ? { before } : {}) });
      setEntries((current) => (before ? [...(current ?? []), ...page.entries] : page.entries));
      setNext(page.next);
      setFailed(false);
    } catch { setFailed(true); }
  }, [name]);
  const verify = useCallback(async () => {
    setBusy(true);
    try { setVerdict(await api.verifyAudit()); } catch { setVerdict(undefined); } finally { setBusy(false); }
  }, []);
  useEffect(() => { setEntries(undefined); void load(); void verify(); }, [load, verify]);

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-3">
        {verdict && (verdict.ok
          ? <Badge tone="success"><ShieldCheck />{t("무결성 확인됨")} · {t("{n}건", { n: verdict.checked })}</Badge>
          : <Badge tone="danger"><ShieldAlert />{verdict.reason === "missing" ? t("기록이 지워졌습니다") : t("기록이 수정됐습니다")} · #{verdict.broken_at}</Badge>)}
        <Button type="button" variant="outline" size="sm" className="ml-auto" disabled={busy} onClick={() => { void load(); void verify(); }}><RefreshCw className={busy ? "animate-spin" : undefined} />{t("새로고침")}</Button>
      </div>
      <div className="overflow-hidden rounded-lg border border-border bg-card">
        <Table>
          <TableHeader><TableRow><TableHead className="w-44">{t("시각")}</TableHead><TableHead className="w-32">{t("작업자")}</TableHead><TableHead className="w-36">{t("작업")}</TableHead><TableHead>{t("내용")}</TableHead></TableRow></TableHeader>
          <TableBody>
            {entries?.map((entry) => {
              const expandable = entry.action === "environment.update" && entry.changes.length > 0;
              return (
                <TableRow key={entry.seq} className={expandable ? "cursor-pointer" : undefined} onClick={() => expandable && setOpen(open === entry.seq ? undefined : entry.seq)} aria-expanded={expandable ? open === entry.seq : undefined}>
                  <TableCell className="whitespace-nowrap align-top tabular-nums text-muted-foreground">{formatDateTimeWithYear(entry.at)}</TableCell>
                  <TableCell className="align-top">{entry.actor}</TableCell>
                  <TableCell className="align-top"><Badge tone={ACTION_TONE[entry.action] ?? "neutral"}>{t(ACTION_LABEL[entry.action] ?? entry.action)}</Badge></TableCell>
                  <TableCell className="align-top">
                    <div className="text-muted-foreground">{summarize(entry)}</div>
                    {open === entry.seq && (
                      <dl className="m-0 mt-2 grid gap-1.5">
                        {entry.changes.map((change) => {
                          const line = describeChange(change);
                          return (
                            <div key={change.field} className="grid grid-cols-[8rem_minmax(0,1fr)] gap-3 text-sm">
                              <dt className="text-muted-foreground">{line.label}</dt>
                              <dd className="m-0 min-w-0 break-words">
                                {line.added || line.removed ? (
                                  <span className="flex flex-wrap gap-1">
                                    {line.added?.map((item) => <Badge key={`+${item}`} tone="neutral"><Plus />{item}</Badge>)}
                                    {line.removed?.map((item) => <Badge key={`-${item}`} tone="neutral" className="line-through"><Minus />{item}</Badge>)}
                                  </span>
                                ) : <><span className="text-muted-foreground">{line.before}</span> → <span className="font-medium">{line.after}</span></>}
                              </dd>
                            </div>
                          );
                        })}
                      </dl>
                    )}
                  </TableCell>
                </TableRow>
              );
            })}
            {!entries && !failed && <TableRow><TableCell colSpan={4}><Skeleton className="h-6 w-full" /></TableCell></TableRow>}
            {failed && <TableRow><TableCell colSpan={4} className="py-6 text-center text-destructive">{t("이력을 불러오지 못했습니다.")}</TableCell></TableRow>}
            {entries?.length === 0 && <TableRow><TableCell colSpan={4} className="py-6 text-center text-muted-foreground">{t("기록이 없습니다.")}</TableCell></TableRow>}
          </TableBody>
        </Table>
      </div>
      {next != null && <Button type="button" variant="outline" size="sm" className="self-center" onClick={() => void load(next)}>{t("이전 기록 더 보기")}</Button>}
    </div>
  );
}
