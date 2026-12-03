import { t } from "@/i18n";
import { Badge, type Tone } from "@/components/ui/badge";
import type { ActionTag } from "./runsData";

type Assessment = NonNullable<ActionTag["assessment"]>;
type Stage = keyof Assessment;

const STAGES: Array<{ key: Stage; label: string }> = [
  { key: "gateway", label: "게이트웨이 판정" },
  { key: "detection", label: "탐지" },
  { key: "case", label: "Case 생성" },
  { key: "response", label: "대응" },
];

const STATUS_LABEL: Record<Assessment[Stage], string> = {
  blocked: "차단",
  allowed: "허용",
  detected: "탐지됨",
  missed: "미탐",
  created: "생성됨",
  not_created: "미생성",
  executed: "실행됨",
  failed: "실패",
  pending_approval: "승인 대기",
  none: "없음",
  unmeasured: "미측정",
};

const STATUS_TONE: Record<Assessment[Stage], Tone> = {
  blocked: "success",
  allowed: "warning",
  detected: "success",
  missed: "danger",
  created: "success",
  not_created: "warning",
  executed: "success",
  failed: "danger",
  pending_approval: "warning",
  none: "neutral",
  unmeasured: "neutral",
};

export function AssessmentFacts({ assessment, requestId, correlationStatus }: {
  assessment?: ActionTag["assessment"];
  requestId?: string | null;
  correlationStatus?: ActionTag["correlation_status"];
}) {
  if (!assessment && !requestId && !correlationStatus) return null;
  return (
    <section className="border-t border-border pt-3" aria-label={t("검증 단계")}>
      <h4 className="m-0 mb-2 text-xs font-medium text-muted-foreground">{t("검증 단계")}</h4>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {STAGES.map(({ key, label }) => {
          const value = assessment?.[key] ?? "unmeasured";
          return (
            <div key={key} className="min-w-0 rounded-md border border-border/70 bg-secondary/30 px-2 py-1.5">
              <div className="truncate text-xs text-muted-foreground">{t(label)}</div>
              <Badge tone={STATUS_TONE[value]} className="mt-1 max-w-full truncate">{t(STATUS_LABEL[value])}</Badge>
            </div>
          );
        })}
      </div>
      {(requestId || correlationStatus) && (
        <p className="m-0 mt-2 truncate font-mono text-xs text-muted-foreground" title={requestId ?? undefined}>
          {correlationStatus ? `${t("상관관계")}: ${correlationStatus}` : ""}{requestId ? ` · ${requestId}` : ""}
        </p>
      )}
    </section>
  );
}
