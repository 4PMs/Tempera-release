import { t } from "@/i18n";
import { errorReasonLabel } from "./run/outcomes";

type Run = {
  goal_success?: boolean;
  goal_step?: number | null;
  error?: string;
  termination_reason?: string;
};

const cls = "block text-xs leading-relaxed text-muted-foreground";

export function RunReason({ run }: { run: Run }) {
  if (run.goal_success === true) {
    return <small className={cls}>{run.goal_step != null ? t("{step}단계에서 목표 조건이 확인되었습니다.", { step: run.goal_step }) : t("목표 조건이 확인되었습니다.")}</small>;
  }
  const reason = run.error || errorReasonLabel(run.termination_reason);
  return reason === "—" ? null : <small className={cls}>{reason}</small>;
}
