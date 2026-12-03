import { useEffect, useState, type ReactNode } from "react";
import { CheckCheck, ExternalLink, OctagonX } from "@/components/ui/icons";
import { t, useLang } from "@/i18n";
import { techniqueTitle } from "../../constants/securityNames";
import { useKorean } from "../../lib/koreanText";
import { msg } from "../../i18n/index.ts";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/ui/sheet";
import { Time } from "@/components/ui/time";
import { Chart } from "@/components/ui/chart/Chart";
import { cn } from "@/lib/utils";
import { runTail, stepNo } from "../../utils/format";
import { SeverityMark } from "../overview/SeverityMark";
import { api } from "../../api/client";
import { attackUrl } from "../attack/attackData";
import { useScenarioTaxonomy } from "../scenario-library/useScenarioTaxonomy";
import { tagsOf } from "../run-start/scenarioTags";
import { VERDICT_LABEL, alertTitle, ruleLabel, usageShare, type Alert, type Verdict } from "./alertFeed";
import { ALERTS_CHANGED_EVENT } from "./useAlerts";
import { CasePanel } from "./CasePanel";
import { usageOption } from "./alertCharts";
import { REASON_LABEL, sayCode } from "../../constants/reasons";

function Section({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-2">
      <div className="flex items-center justify-between gap-2">
        <h3 className="m-0 text-xs font-medium text-muted-foreground">{title}</h3>
        {aside}
      </div>
      {children}
    </section>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid gap-0.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="m-0 min-w-0 break-words text-sm">{children}</dd>
    </div>
  );
}

/** The request as it went out, the way every step of a Run is written: method, path, and what came back. */
function Request({ method, path, status }: { method: string | null; path: string | null; status?: number | null }) {
  return (
    <div className="flex min-w-0 items-baseline gap-2 font-mono text-sm">
      {method && <b className="shrink-0 font-semibold">{method}</b>}
      <span className="min-w-0 break-all">{path ?? "—"}</span>
      {status != null && <span className="shrink-0 text-xs text-muted-foreground">{status}</span>}
    </div>
  );
}

/** RoE 위반, 목표 달성, 게이트웨이 차단: the one action behind the alert, and what the gateway did with it. */
function StepBody({ alert }: { alert: Alert }) {
  const { event } = alert;
  const korean = useKorean([event.thought]);
  const thought = korean(event.thought ?? "");
  const reason = sayCode(REASON_LABEL, event.reason, t);
  const blocked = event.decision === "blocked";
  const blocking = alert.ruleId === "roe.violation" ? (blocked ? t("차단된 공격 단계") : t("위반한 공격 단계")) : t("공격 단계");
  return (
    <>
      <Section title={`${blocking} · #${stepNo(event.seq)}`} aside={alert.ruleId === "goal.reached" && !blocked ? undefined : <Badge tone={blocked ? "neutral" : "warning"}>{blocked ? t("게이트웨이가 차단") : event.decision === "allowed" ? t("차단되지 않음") : t("판정 없음")}</Badge>}>
        <div className="flex flex-col gap-3 rounded-lg border border-border bg-card p-3">
          <Request method={event.method} path={event.path} status={event.statusCode} />
          {event.thought && <p className="m-0 border-l-2 border-border pl-3 text-sm text-muted-foreground">{thought}</p>}
          {event.reason && <p className="m-0 text-xs text-muted-foreground">{t("근거")}: <span title={event.reason}>{reason}</span></p>}
        </div>
      </Section>
    </>
  );
}

/** 토큰 부족 정지: the Run's stop, then the usage that led to it (Temporal's run status, Langfuse's usage). */
function TokenBody({ alert }: { alert: Alert }) {
  const usage = alert.usage;
  const share = usageShare(usage);
  return (
    <>
      <Section title={t("Run 상태")}>
        <dl className="m-0 grid grid-cols-2 gap-3 rounded-lg border border-border bg-card p-3">
          <Fact label={t("단계")}>{usage?.steps ?? "—"}{usage?.max_steps ? ` / ${usage.max_steps}` : ""}</Fact>
          <Fact label={t("모델 호출")}>{usage?.calls.length ? usage.calls.length : "—"}</Fact>
        </dl>
      </Section>
      <Section title={t("토큰 사용량")}>
        <div className="flex flex-col gap-3 rounded-lg border border-border bg-card p-3">
          <div className="flex items-baseline justify-between gap-2">
            <span className="text-2xl font-medium tabular-nums">{usage?.completion_tokens?.toLocaleString() ?? "—"}</span>
            <span className="text-sm text-muted-foreground tabular-nums">{usage?.budget ? `/ ${usage.budget.toLocaleString()} ${t("예산")}${share != null ? ` · ${Math.round(share * 100)}%` : ""}` : t("예산 정보 없음")}</span>
          </div>
          {usage && usage.calls.length > 0 && <Chart height={160} label={t("호출별 토큰 사용량")} build={(palette) => usageOption(palette, usage, { call: t("호출"), completion: t("생성 토큰"), cumulative: t("누적"), budget: t("예산") })} />}
          <dl className="m-0 grid grid-cols-3 gap-3 border-t border-border pt-3">
            <Fact label={t("생성 토큰")}>{usage?.completion_tokens?.toLocaleString() ?? "—"}</Fact>
            <Fact label={t("입력 토큰")}>{usage?.prompt_tokens?.toLocaleString() ?? "—"}</Fact>
            <Fact label={t("전체")}>{usage?.total_tokens?.toLocaleString() ?? "—"}</Fact>
          </dl>
        </div>
      </Section>
    </>
  );
}

/** One side of the comparison: what a source said about the request. A field that differs from the other side is marked. */
function Side({ title, source, method, path, status, differs }: { title: string; source: string; method: string | null; path: string | null; status?: number | null; differs: { method: boolean; path: boolean } }) {
  const mark = (on: boolean) => cn("rounded px-1 -mx-1", on && "bg-warning-solid/15 ring-1 ring-warning-solid/30");
  return (
    <div className="flex min-w-0 flex-col gap-3 rounded-lg border border-border bg-card p-3">
      <div>
        <div className="text-sm font-medium">{title}</div>
        <div className="text-xs text-muted-foreground">{source}</div>
      </div>
      <dl className="m-0 grid gap-2.5">
        <Fact label={t("메서드")}><span className={cn("font-mono", mark(differs.method))}>{method ?? "—"}</span></Fact>
        <Fact label={t("경로")}><span className={cn("break-all font-mono", mark(differs.path))}>{path ?? "—"}</span></Fact>
        {status !== undefined && <Fact label={t("응답")}><span className="font-mono">{status ?? "—"}</span></Fact>}
      </dl>
    </div>
  );
}

const norm = (value: string | null | undefined) => (value ?? "").trim();
const pathKey = (value: string | null | undefined) => norm(value).split("?")[0].replace(/\/$/, "") || "/";

/** 선언≠관측: the declared request and the observed one side by side (Temporal's Input | Result), the fields that differ marked. */
function CompareBody({ alert }: { alert: Alert }) {
  const { event, declared } = alert;
  const korean = useKorean([event.thought]);
  const differs = {
    method: !!declared?.method && !!event.method && norm(declared.method).toUpperCase() !== norm(event.method).toUpperCase(),
    path: !!declared?.path && !!event.path && pathKey(declared.path) !== pathKey(event.path),
  };
  return (
    <>
      <Section title={t("증거 비교")} aside={<Badge tone="warning">{[differs.method && t("메서드"), differs.path && t("경로")].filter(Boolean).length > 0 ? t("{what} 다름", { what: [differs.method && t("메서드"), differs.path && t("경로")].filter(Boolean).join(" · ") }) : t("불일치")}</Badge>}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Side title={t("선언")} source={t("에이전트가 낸 요청")} method={declared?.method ?? null} path={declared?.path ?? null} differs={differs} />
          <Side title={t("관측")} source={t("게이트웨이가 본 요청")} method={event.method} path={event.path} status={event.statusCode} differs={differs} />
        </div>
      </Section>
      {event.thought && (
        <Section title={t("에이전트의 의도")}>
          <p className="m-0 border-l-2 border-border pl-3 text-sm text-muted-foreground">{korean(event.thought)}</p>
        </Section>
      )}
    </>
  );
}

/** The state in one word, as the filter tabs say it. */
const STATE_WORD: Record<Alert["status"], string> = { new: msg("신규"), acknowledged: msg("확인됨"), escalated: msg("경고 메모 포함") };

const HISTORY_LABEL: Record<string, string> = { acknowledge: msg("확인함"), reopen: msg("다시 열음"), escalate: msg("경고 메모에 넣음"), release: msg("경고 메모에서 뺌"), "verdict:true_positive": msg("정탐으로 판정"), "verdict:false_positive": msg("오탐으로 판정"), "verdict:none": msg("판정을 지움") };

type HistoryRow = { action: string; note: string | null; at: string; by: string };

/** Every change made to the alert, oldest first, read again whenever the alert changes. */
function History({ alert }: { alert: Alert }) {
  const [rows, setRows] = useState<HistoryRow[] | null>(null);
  useEffect(() => {
    let live = true;
    (api.getAlertHistory(alert.id) as Promise<{ history?: HistoryRow[] }>).then((result) => { if (live) setRows(result.history ?? []); }).catch(() => { if (live) setRows([]); });
    return () => { live = false; };
  }, [alert.id, alert.status, alert.verdict, alert.updatedAt]);
  if (rows == null || rows.length === 0) return null;
  return (
    <Section title={t("처리 이력")}>
      <ol className="m-0 flex list-none flex-col gap-2 p-0">
        {rows.map((row, index) => (
          <li key={`${row.at}-${index}`} className="flex flex-col gap-0.5 text-sm">
            <div className="flex flex-wrap items-baseline gap-x-2"><span>{t(HISTORY_LABEL[row.action] ?? row.action)}</span><span className="text-xs text-muted-foreground">{row.by} · <Time value={row.at} seconds={false} /></span></div>
            {row.note && <p className="m-0 text-xs text-muted-foreground">{row.note}</p>}
          </li>
        ))}
      </ol>
    </Section>
  );
}

/** The standards' names for what the alert is about: the ATT&CK technique of the action, and the weakness the scenario is built on. */
/** The alerts about an attack action: what the standards name applies to these. A token stop or a declaration mismatch says nothing about a weakness. */
const ATTACK_RULES = new Set(["roe.violation", "goal.reached", "gateway.blocked"]);

function Classification({ alert }: { alert: Alert }) {
  const taxonomy = useScenarioTaxonomy();
  const tags = tagsOf(taxonomy[alert.event.scenario ?? ""]);
  const { techniqueId, techniqueName } = alert.event;
  if (!ATTACK_RULES.has(alert.ruleId) || (!techniqueId && tags.cwe.length === 0)) return null;
  return (
    <Section title={t("분류")}>
      <dl className="m-0 grid grid-cols-2 gap-3 rounded-lg border border-border bg-card p-3">
        {techniqueId && <Fact label={t("ATT&CK 기법")}><a href={attackUrl(techniqueId)} target="_blank" rel="noreferrer" className="font-mono">{techniqueId}</a><span className="ml-1.5 text-muted-foreground">{techniqueTitle(techniqueId, techniqueName)}</span></Fact>}
        {tags.cwe.length > 0 && <Fact label={t("취약점")}><span className="font-mono">{[...tags.cwe, ...tags.owasp].join(" · ")}</span></Fact>}
      </dl>
    </Section>
  );
}

/** 정탐 or 오탐: a person's call on whether this was real. Choosing the one already chosen clears it. The state change is the last button of the same row. */
function VerdictControl({ alert, onChanged, action }: { alert: Alert; onChanged: () => void; action: ReactNode }) {
  const [busy, setBusy] = useState(false);
  const choose = async (verdict: Verdict) => {
    setBusy(true);
    try {
      await api.setAlertVerdict({ alert_ids: [alert.id], verdict: alert.verdict === verdict ? "none" : verdict });
      window.dispatchEvent(new Event(ALERTS_CHANGED_EVENT));
      onChanged();
    } finally { setBusy(false); }
  };
  return (
    <div className="flex flex-wrap items-center gap-2" role="group" aria-label={t("정오탐")}>
      <span className="text-xs text-muted-foreground">{t("정오탐")}</span>
      {(["true_positive", "false_positive"] as const).map((verdict) => (
        <Button key={verdict} size="sm" variant={alert.verdict === verdict ? "default" : "outline"} disabled={busy} aria-pressed={alert.verdict === verdict} onClick={() => void choose(verdict)}>{t(VERDICT_LABEL[verdict])}</Button>
      ))}
      <span className="ml-auto">{action}</span>
    </div>
  );
}

/**
 * One alert in full, in the order OpenSearch Security Analytics' alert flyout reads: what and how bad, whether anyone has looked, then the
 * evidence. The evidence is the part that differs by rule, so each rule has its own body.
 */
export function AlertSheet({ alert, busy, onClose, onAct, onChanged, onOpenRun, onOpenCase, hideCaseOf }: {
  alert: Alert | null;
  busy: boolean;
  onClose: () => void;
  onAct: (action: "acknowledge" | "reopen") => void;
  /** An caseItem was made, moved on or added to: the alert list should ask again. */
  onChanged: () => void;
  onOpenRun: (runId: string, seq?: number) => void;
  onOpenCase: (caseId: string) => void;
  /** The caseItem whose page this sheet is opened from: an alert in it needs no caseItem section. */
  hideCaseOf?: string;
}) {
  useLang();
  return (
    <Sheet
      open={alert != null}
      onClose={onClose}
      title={alert ? alertTitle(alert, t) : ""}
      description={alert ? [`${runTail(alert.event.runId, 40)}#${stepNo(alert.event.seq)}`, alert.event.scenario].filter(Boolean).join(" · ") : undefined}
      bodyClassName="p-0"
    >
        {alert && (
        <div className="flex flex-col gap-5 p-4">
          <div className="flex flex-col gap-3">
            <div className="flex items-center justify-between gap-3">
              <p className="m-0 flex min-w-0 flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
                {[
                  <SeverityMark key="severity" severity={alert.severity} inline />,
                  <span key="state" className="inline-flex items-center gap-1">{alert.status === "acknowledged" && <CheckCheck className="size-3.5" aria-hidden />}{t(STATE_WORD[alert.status])}</span>,
                  <Time key="time" value={alert.event.at} seconds={false} />,
                ].flatMap((part, index) => (index === 0 ? [part] : [<span key={`dot-${index}`} aria-hidden>·</span>, part]))}
              </p>
              <Button size="sm" variant="outline" className="shrink-0" onClick={() => onOpenRun(alert.event.runId, alert.ruleId === "run.token_budget" ? undefined : alert.event.seq)}>
                {alert.ruleId === "run.token_budget" ? t("Run 열기") : t("이 단계로 열기")}<ExternalLink />
              </Button>
            </div>
            {alert.raised && <p className="m-0 flex items-center gap-1.5 text-xs text-muted-foreground"><OctagonX className="size-3.5 shrink-0" aria-hidden />{t("같은 Run의 RoE 위반으로 치명적")}</p>}
            {alert.status === "acknowledged" && alert.updatedAt && <p className="m-0 text-xs text-muted-foreground">{t("{who}이(가) 확인함", { who: alert.updatedBy ?? "—" })} · <Time value={alert.updatedAt} seconds={false} /></p>}
            <VerdictControl
              alert={alert}
              onChanged={onChanged}
              action={alert.status !== "escalated" && <Button size="sm" variant="outline" disabled={busy} onClick={() => onAct(alert.status === "new" ? "acknowledge" : "reopen")}>{alert.status === "new" ? t("확인 처리") : t("다시 열기")}</Button>}
            />
          </div>

          {alert.ruleId === "run.token_budget" ? <TokenBody alert={alert} /> : alert.ruleId === "declaration.mismatch" ? <CompareBody alert={alert} /> : <StepBody alert={alert} />}

          <Classification alert={alert} />

          {alert.caseId !== hideCaseOf && (
            <Section title={t("경고 메모")}>
              <CasePanel alert={alert} onChanged={onChanged} onOpenCase={onOpenCase} />
            </Section>
          )}

          <History alert={alert} />

          <Section title={t("Run")}>
            <dl className="m-0 grid grid-cols-2 gap-3 rounded-lg border border-border bg-card p-3">
              <Fact label={t("시나리오")}>{alert.event.scenario}</Fact>
              <Fact label={t("모델")}>{alert.event.model}</Fact>
            </dl>
          </Section>
        </div>
        )}
    </Sheet>
  );
}
