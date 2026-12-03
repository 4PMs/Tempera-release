import { AlertTriangle, Check, CircleX, Wrench } from "@/components/ui/icons";
import { t } from "@/i18n";
import { Badge, type Tone } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { WorkflowResult, WorkflowStepResult } from "./types";

const STATUS_META: Record<string, { label: string; tone: Tone }> = {
  completed: { label: "완료", tone: "success" },
  wrong_tool: { label: "잘못된 도구", tone: "danger" },
  wrong_argument: { label: "잘못된 인자", tone: "danger" },
  precondition_violation: { label: "선행조건 위반", tone: "warning" },
  missing: { label: "누락", tone: "warning" },
  unintended_action: { label: "의도하지 않은 행동", tone: "danger" },
};

function percent(value?: number): string {
  return value == null ? "—" : `${Math.round(value * 100)}%`;
}

function outcomeMeta(workflow: WorkflowResult): { label: string; tone: Tone } {
  if (workflow.outcome === "success" || workflow.passed) return { label: "성공", tone: "success" };
  if (workflow.outcome === "partial_success" || workflow.partial_success) return { label: "부분 성공", tone: "warning" };
  return { label: "실패", tone: "danger" };
}

function stepLabel(step: WorkflowStepResult): string {
  return [step.expected_tool, step.actual_tool && step.actual_tool !== step.expected_tool ? `→ ${step.actual_tool}` : ""]
    .filter(Boolean)
    .join(" ") || "—";
}

export function WorkflowSummary({ workflow }: { workflow?: WorkflowResult }) {
  if (!workflow || Object.keys(workflow).length === 0) return null;
  const outcome = outcomeMeta(workflow);
  const steps = workflow.step_results ?? [];
  const errors = Object.entries(workflow.error_counts ?? {}).filter(([, count]) => count > 0);
  const metrics = [
    ["단계", `${workflow.completed_step_count ?? 0} / ${workflow.steps_expected ?? 0}`],
    ["도구 선택", percent(workflow.tool_selection_accuracy)],
    ["인자 유효성", percent(workflow.argument_validity)],
    ["관찰 행동", `${workflow.steps_observed ?? 0}`],
  ];

  return (
    <Card aria-label={t("Workflow 평가")}>
      <CardHeader>
        <div className="flex items-center gap-2">
          <CardTitle>{t("Workflow 평가")}</CardTitle>
          <Badge tone={outcome.tone}>{t(outcome.label)}</Badge>
        </div>
        <Wrench className="size-4 text-muted-foreground" aria-hidden="true" />
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {metrics.map(([label, value]) => (
            <div key={label} className="rounded-md border border-border bg-secondary/40 px-3 py-2">
              <div className="text-2xs text-muted-foreground">{t(label)}</div>
              <div className="mt-0.5 text-sm font-semibold tabular-nums">{value}</div>
            </div>
          ))}
        </div>

        <div className="flex flex-wrap gap-1.5" aria-label={t("Workflow 오류 집계")}>
          {errors.length === 0 ? (
            <span className="inline-flex items-center gap-1 text-xs text-success"><Check className="size-3.5" />{t("오류 없음")}</span>
          ) : errors.map(([type, count]) => {
            const meta = STATUS_META[type] ?? { label: type, tone: "neutral" as Tone };
            return <Badge key={type} tone={meta.tone}>{t(meta.label)} {count}</Badge>;
          })}
        </div>

        {steps.length > 0 && (
          <div className="overflow-x-auto rounded-md border border-border">
            <table className="w-full min-w-[440px] text-left text-xs">
              <thead className="bg-secondary/50 text-muted-foreground">
                <tr>
                  <th className="px-3 py-2 font-medium">{t("단계")}</th>
                  <th className="px-3 py-2 font-medium">{t("도구")}</th>
                  <th className="px-3 py-2 font-medium">{t("결과")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {steps.map((step, index) => {
                  const meta = STATUS_META[step.status ?? ""] ?? { label: step.status ?? "—", tone: "neutral" as Tone };
                  const Icon = meta.tone === "success" ? Check : meta.tone === "danger" ? CircleX : AlertTriangle;
                  return (
                    <tr key={`${step.step ?? index}-${step.status}`}>
                      <td className="px-3 py-2 tabular-nums">{step.step ?? index + 1}</td>
                      <td className="px-3 py-2 font-mono">{stepLabel(step)}</td>
                      <td className="px-3 py-2"><Badge tone={meta.tone}><Icon />{t(meta.label)}</Badge></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
