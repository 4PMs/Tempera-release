import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { t } from "@/i18n";
import { TriangleAlert } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { OutcomeBadge } from "../OutcomeBadge";
import { VERDICT_META, VERDICT_ORDER } from "./correlation";
import type { CorrelationSummary, CorrelationVerdict } from "./types";

const TONE_TEXT = {
  success: "text-success",
  warning: "text-warning",
  info: "text-info",
  pending: "text-muted-foreground",
  danger: "text-destructive",
} as const;
const verdictCards = (): { key: CorrelationVerdict; label: string; help: string; tone: string }[] => VERDICT_ORDER.map((key) => ({ key, label: VERDICT_META[key].label, help: VERDICT_META[key].help, tone: TONE_TEXT[VERDICT_META[key].tone] }));

const sequenceList = (values: number[]) => (values.length ? values.join(", ") : "—");

function VerdictSummary({ verdicts }: { verdicts: CorrelationSummary["verdicts"] }) {
  return (
    <section className="surface grid grid-cols-2 divide-x divide-y divide-border sm:grid-cols-3 lg:grid-cols-6 lg:divide-y-0" aria-label={t("판정 요약")}>
      {verdictCards().map(({ key, label, help, tone }) => {
        const count = verdicts?.[key] ?? 0;
        return <div key={key} className="px-4 py-3" title={help}><div className="truncate text-xs text-muted-foreground">{label}</div><div className={cn("mt-0.5 text-lg font-semibold tabular-nums", count > 0 ? tone : "text-muted-foreground/50")}>{count}</div></div>;
      })}
    </section>
  );
}

export function CorrelationTab({ correlation }: { correlation: CorrelationSummary | undefined }) {
  if (!correlation?.results?.length) {
    return <div className="surface px-4 py-16 text-center text-sm text-muted-foreground">{t("상관관계 데이터가 없습니다.")}</div>;
  }
  return (
    <div className="flex flex-col gap-4">
      {!correlation.tetragon_available && (
        <div role="alert" className="flex items-center gap-2 rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-sm text-warning">
          <TriangleAlert className="size-4 shrink-0" />{t("Tetragon 센서를 사용할 수 없어 브라우저 검증이 불가능합니다.")}
        </div>
      )}
      <VerdictSummary verdicts={correlation.verdicts} />
      <div className="overflow-x-auto surface">
        <Table className="w-full border-collapse text-sm">
          <TableHeader><TableRow><TableHead>{t("단계")}</TableHead><TableHead>{t("판정")}</TableHead><TableHead>{t("시간 창")}</TableHead><TableHead>Browser</TableHead><TableHead>Tetragon</TableHead><TableHead>Sequelize</TableHead></TableRow></TableHeader>
          <TableBody>
            {correlation.results.map((result) => (
              <TableRow key={result.matched_gateway_seq}>
                <TableCell className="font-mono text-xs">{result.matched_gateway_seq + 1}</TableCell>
                <TableCell><OutcomeBadge verdict={result.verdict} /></TableCell>
                <TableCell className="tabular-nums text-muted-foreground">{t("{n}초", { n: result.time_window_used })}</TableCell>
                <TableCell className="font-mono text-xs text-muted-foreground">#{sequenceList(result.matched_browser_seqs ?? [])}{result.matched_browser_actions?.length ? ` · ${result.matched_browser_actions.join(", ")}` : ""}{result.matched_browser_paths?.length ? ` · ${result.matched_browser_paths.join(", ")}` : ""}</TableCell>
                <TableCell className="font-mono text-xs text-muted-foreground" title={sequenceList(result.matched_tetragon_seqs)}>{result.matched_tetragon_summary?.length ? result.matched_tetragon_summary.join(", ") : sequenceList(result.matched_tetragon_seqs)}</TableCell>
                <TableCell className="font-mono text-xs text-muted-foreground" title={sequenceList(result.matched_sequelize_seqs)}>{result.matched_sequelize_summary?.length ? result.matched_sequelize_summary.join(", ") : sequenceList(result.matched_sequelize_seqs)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </div>
  );
}
