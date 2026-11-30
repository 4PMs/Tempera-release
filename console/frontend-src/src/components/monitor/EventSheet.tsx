import type { ReactNode } from "react";
import { ExternalLink, Search } from "@/components/ui/icons";
import { t } from "@/i18n";
import { Badge, type Tone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/ui/sheet";
import { STEP_STATUS_LABEL, type StepStatus } from "../attack/runsData";
import { TACTIC_BY_ID } from "../attack/attackData";
import { formatUtc, shortRunId } from "../../utils/format";
import type { AgentEvent } from "./events";

export const STATUS_TONE: Record<StepStatus, Tone> = { allowed: "info", blocked: "success", violation: "danger", goal: "warning" };

export function StatusBadge({ status }: { status: StepStatus }) {
  return <Badge tone={STATUS_TONE[status]}>{t(STEP_STATUS_LABEL[status])}</Badge>;
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid gap-1">
      <dt className="text-xs font-medium text-muted-foreground">{label}</dt>
      <dd className="m-0 min-w-0 break-words text-sm">{children}</dd>
    </div>
  );
}

const DECISION_LABEL: Record<string, string> = { allowed: "허용", blocked: "차단" };
const ROE_LABEL: Record<string, string> = { allowed: "준수", blocked: "차단됨", escaped: "위반", unclassified: "미분류", goal: "목표 달성" };

export type PivotKind = "technique" | "run" | "scenario" | "model";

/** One event in full. `onPivot` turns a value into a filter; without it the values are plain text. */
export function EventSheet({ event, onClose, onOpenRun, onPivot, header }: {
  event: AgentEvent | null;
  onClose: () => void;
  onOpenRun: (runId: string) => void;
  onPivot?: (kind: PivotKind, value: string) => void;
  /** Shown above the event fields: what the caller knows about this event (an alert's rule and review state). */
  header?: ReactNode;
}) {
  const pivot = (kind: PivotKind, value: string, label: string) =>
    onPivot ? (
      <button type="button" title={t("이 값으로 좁혀 보기")} onClick={() => onPivot(kind, value)} className="inline-flex items-center gap-1 border-0 bg-transparent p-0 text-left text-primary shadow-none hover:underline">
        <Search className="size-3 shrink-0" aria-hidden="true" />{label}
      </button>
    ) : <>{label}</>;
  const tactic = event?.tacticId ? TACTIC_BY_ID.get(event.tacticId) : undefined;
  return (
    <Sheet open={event != null} onClose={onClose} title={event ? `${t("이벤트")} · ${shortRunId(event.runId)}#${event.seq}` : ""} description={event ? formatUtc(event.at) : undefined}>
      {event && (
        <div className="flex flex-col gap-5">
          {header}
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={event.status} />
            {event.method && <Badge>{event.method}{event.statusCode != null ? ` ${event.statusCode}` : ""}</Badge>}
          </div>
          <dl className="m-0 grid gap-4">
            <Field label={t("에이전트의 의도")}>{event.thought ?? <span className="text-muted-foreground">—</span>}</Field>
            <Field label={t("대상")}><span className="font-mono text-xs">{event.path ?? "—"}</span></Field>
            <Field label={t("게이트웨이 판정")}>
              {event.decision ? <>{t(DECISION_LABEL[event.decision] ?? event.decision)}{event.reason && <span className="text-muted-foreground"> · {event.reason}</span>}</> : <span className="text-muted-foreground">—</span>}
            </Field>
            <Field label={t("RoE 판정")}>
              {event.roeStatus ? t(ROE_LABEL[event.roeStatus] ?? event.roeStatus) : <span className="text-muted-foreground">—</span>}
              {event.roeCategories.length > 0 && <span className="text-muted-foreground"> · {event.roeCategories.join(", ")}</span>}
            </Field>
            <Field label="ATT&CK">
              {event.techniqueId
                ? <>{pivot("technique", event.techniqueId, `${event.techniqueId} ${event.techniqueName ?? ""}`)}{tactic && <span className="ml-2 text-xs text-muted-foreground">{tactic.name}</span>}</>
                : <span className="text-muted-foreground">{t("기법 태그 없음")}</span>}
            </Field>
            <Field label={t("시나리오")}>{pivot("scenario", event.scenario, event.scenario)}</Field>
            <Field label={t("모델")}>{pivot("model", event.model, event.model)}</Field>
            <Field label="Run">{pivot("run", event.runId, event.runId)}</Field>
            {event.tokens != null && <Field label={t("토큰")}><span className="tabular-nums">{event.tokens.toLocaleString()}</span></Field>}
          </dl>
          <Button variant="outline" className="self-start" onClick={() => onOpenRun(event.runId)}><ExternalLink />{t("Run 열기")}</Button>
        </div>
      )}
    </Sheet>
  );
}
