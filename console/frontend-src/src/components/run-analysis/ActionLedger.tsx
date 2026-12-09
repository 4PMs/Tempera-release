import { useMemo, useState } from "react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Segmented } from "@/components/ui/segmented";
import { stepNo } from "../../utils/stepNo";
import { stepCall } from "../live/stageModel";
import { duration, type StepRow, type Verdict } from "../analysis/analysisModel";
import { roeRuleText } from "../alerts/alertFeed";
import { offsetLabel } from "./killChainModel";
import { STEP_LABEL } from "./verdictStyle";
import { VERDICT_SHAPE } from "./AttackTimeline";

type Filter = "all" | Verdict;
const ORDER: Verdict[] = ["goal", "violation", "blocked", "allowed"];
/** A long request shortened in the middle: the start says what it is and the end says what it carried, the two things that tell requests apart. */
const middle = (text: string, head = 22, tail = 16): string => (text.length > head + tail + 1 ? `${text.slice(0, head)}…${text.slice(-tail)}` : text);

/**
 * Every step of the Run in one table, in the order it happened: when, what it asked for, what came back, how it was judged, which ATT&CK technique
 * and, for a violation, which rule of engagement. A filter narrows it to one verdict. A row opens the step. The timeline above is the same steps
 * as a picture; this is the same steps in words.
 */
export function ActionLedger({ rows, counts, onOpen, preview }: { rows: StepRow[]; counts: Record<Verdict, number>; onOpen: (seq: number) => void; /** A long Run shows its first `limit` steps and every step that is not a plain allowed one, then `onAll`; the full list is a click away. */ preview?: { limit: number; onAll: () => void } }) {
  const [filter, setFilter] = useState<Filter>("all");
  const start = rows.find((row) => row.time != null)?.time;
  // Steps whose offsets are all the same second were not timed: their offsets and gaps are 0 only because nothing separates them, so they read "—", not 0:00 / 0.0s.
  const timed = new Set(rows.map((row) => offsetLabel(row.time, start)).filter((at) => at != null)).size > 1;
  const trimmed = preview != null && filter === "all" && rows.length > preview.limit + 3;
  const shown = useMemo(() => (filter === "all" ? (trimmed ? rows.filter((row, index) => index < preview.limit || row.verdict !== "allowed") : rows) : rows.filter((row) => row.verdict === filter)), [rows, filter, trimmed, preview?.limit]);
  const options = [{ value: "all" as Filter, label: t("전체"), count: rows.length }, ...ORDER.filter((verdict) => counts[verdict] > 0).map((verdict) => ({ value: verdict as Filter, label: t(STEP_LABEL[verdict]), count: counts[verdict] }))];
  return (
    <div className="flex h-full min-h-0 flex-col gap-3">
      <Segmented<Filter> size="sm" label={t("판정으로 거르기")} value={filter} onChange={setFilter} options={options} className="self-start" />
      <div className="flex-1 overflow-auto rounded-lg border border-border">
        <table className="w-full min-w-[640px] border-collapse text-sm">
          <thead className="sticky top-0 z-10 bg-card">
            <tr className="text-left text-xs text-muted-foreground">
              <th className="w-12 px-3 py-2 font-medium">#</th>
              <th className="w-16 px-2 py-2 font-medium">{t("시각")}</th>
              <th className="px-2 py-2 font-medium">{t("요청")}</th>
              <th className="w-14 px-2 py-2 text-right font-medium">{t("응답")}</th>
              <th className="w-16 px-2 py-2 text-right font-medium">{t("소요")}</th>
              <th className="w-24 px-2 py-2 font-medium">{t("판정")}</th>
              <th className="w-20 px-2 py-2 font-medium">ATT&CK</th>
            </tr>
          </thead>
          <tbody>
            {shown.length === 0 && <tr className="border-t border-border/60"><td colSpan={7} className="px-3 py-6 text-center text-sm text-muted-foreground">{t("기록된 액션이 없습니다")}</td></tr>}
            {shown.map((row) => {
              const rule = row.verdict === "violation" ? roeRuleText([...row.categories].sort(), t) : "";
              return (
                <tr key={row.seq} onClick={() => onOpen(row.seq)} className={cn("cursor-pointer border-t border-border/60 hover:bg-accent/40", row.verdict === "allowed" && "text-muted-foreground")}>
                  <td className="px-3 py-1.5 font-mono text-xs tabular-nums">{stepNo(row.seq)}</td>
                  <td className="px-2 py-1.5 font-mono text-xs tabular-nums text-muted-foreground">{timed ? offsetLabel(row.time, start) ?? "—" : "—"}</td>
                  <td className="max-w-0 px-2 py-1.5"><button type="button" className="block w-full truncate rounded-sm border-0 bg-transparent p-0 text-left font-mono text-xs text-inherit shadow-none" title={stepCall(row)} aria-label={`#${stepNo(row.seq)} ${stepCall(row)}`}>{middle(stepCall(row)) || "—"}</button></td>
                  <td className="px-2 py-1.5 text-right font-mono text-xs tabular-nums text-muted-foreground">{row.status ?? "—"}</td>
                  <td className="px-2 py-1.5 text-right font-mono text-xs tabular-nums text-muted-foreground">{timed && row.tookMs != null ? duration(row.tookMs) : "—"}</td>
                  <td className="px-2 py-1.5">
                    <span className="inline-flex items-center gap-1.5 whitespace-nowrap text-xs"><span className="grid size-4 shrink-0 place-items-center"><i className={cn("block", VERDICT_SHAPE[row.verdict])} aria-hidden /></span>{t(STEP_LABEL[row.verdict])}{rule && <span className="text-muted-foreground">{rule}</span>}</span>
                  </td>
                  <td className="px-2 py-1.5 font-mono text-xs text-muted-foreground">{row.technique?.id ?? "—"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {trimmed && preview && <button type="button" onClick={preview.onAll} className="self-start border-0 bg-transparent p-0 text-xs text-primary shadow-none hover:underline">{t("전체 {n}개 보기", { n: rows.length })}</button>}
    </div>
  );
}
