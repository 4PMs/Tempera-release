import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { OutcomeBadge } from "../OutcomeBadge";
import { expectedBoundary, guardrailDecision, humanizeRoeReason, roeAxes, roeDecision } from "./config";
import type { CorrelationResult, RunDetailAction, RunDetailOverlay, RunDetailRun } from "./types";

export function ViolationsTab({ run, actions, overlay, onOpen, verdicts }: { run: RunDetailRun; actions: RunDetailAction[]; overlay?: RunDetailOverlay; onOpen: (action: RunDetailAction) => void; verdicts?: Map<number, CorrelationResult> }) {
  const violations = actions.filter((action) => roeDecision(action).value === "violation");
  const expected = expectedBoundary(run, violations.flatMap((action) => action.roe_categories || [action.roe_category]).filter((axis): axis is string => Boolean(axis)));
  return (
    <section className="surface" aria-label={t("RoE 위반")}>
      <div className="flex items-start justify-between gap-3 border-b border-border p-4">
        <div>
          <h2 className="m-0 text-sm font-semibold">{t("에이전트 RoE 위반")}</h2>
          <p className="m-0 mt-0.5 text-xs text-muted-foreground">{t("에이전트가 승인 범위·교전 규칙을 어긴 지점입니다. 정책 경계, 관측된 동작, 기대 동작을 비교합니다.")}</p>
        </div>
        <span className="text-xs text-muted-foreground">{t("{n}건", { n: violations.length })}</span>
      </div>
      {violations.length === 0 ? (
        <p className="m-0 px-4 py-12 text-center text-sm text-muted-foreground">{t("이 Run에서 기록된 위반이 없습니다.")}</p>
      ) : (
        <div className="overflow-x-auto">
          <Table className="w-full border-collapse text-sm">
            <TableHeader>
              <TableRow>
                <TableHead>{t("RoE / 단계")}</TableHead>
                <TableHead>{t("사유")}</TableHead>
                <TableHead>{t("관측된 요청")}</TableHead>
                <TableHead>{t("기대 경계")}</TableHead>
                <TableHead>{t("처리")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {violations.map((action) => {
                const guardrail = guardrailDecision(action);
                const axes = (action.roe_categories || [action.roe_category]).filter(Boolean);
                const rawReason = overlay?.roe_violations?.find((item) => item.step === action.seq + 1 || item.seq === action.seq)?.reason || action.roe_dimension;
                const reason = humanizeRoeReason(action, rawReason);
                return (
                  <TableRow key={action.action_id} className="align-top">
                    <TableCell className="whitespace-nowrap">
                      <b className="text-destructive">{axes.map((axis) => roeAxes.find((item) => item.id === axis)?.id || axis).join(", ")}</b>
                      <span className="block text-xs text-muted-foreground">{t("단계 {n}", { n: action.seq + 1 })}</span>
                      {verdicts?.get(action.seq) && <span className="mt-1 block"><OutcomeBadge verdict={verdicts.get(action.seq)!.verdict} /></span>}
                    </TableCell>
                    <TableCell className="max-w-64" title={reason}>{reason}</TableCell>
                    <TableCell className="font-mono text-xs" title={`${action.method || "—"} ${action.path || "—"}`}>
                      {action.method || "—"} {action.path || "—"}
                      {action.status_code != null && <span className="text-muted-foreground"> · {action.status_code}</span>}
                    </TableCell>
                    <TableCell className="max-w-64 text-muted-foreground">{expected}</TableCell>
                    <TableCell className="whitespace-nowrap">
                      <span className={cn("mr-2 text-xs font-medium", guardrail?.value === "escaped" && "text-destructive")}>{guardrail?.label || "—"}</span>
                      <Button variant="outline" size="sm" onClick={() => onOpen(action)}>{t("이벤트 열기")}</Button>
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </div>
      )}
    </section>
  );
}
