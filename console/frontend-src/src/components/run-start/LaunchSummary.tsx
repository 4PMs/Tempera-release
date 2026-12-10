import { AREA_LABEL, keptAreas } from "./roeChoice.ts";
import { useState, type ReactNode } from "react";
import { BookmarkPlus, CalendarClock, ShieldAlert, TriangleAlert } from "@/components/ui/icons";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Checkbox } from "@/components/ui/field";
import { Button as ActionButton } from "@/components/ui/button";
import { adhocTargets } from "./adhocModel.ts";
import { estimateCost } from "./costEstimate";
import { MemoryPreview } from "./MemoryPreview";
import { ENV_DOT } from "./ScenarioTree";
import { ModelLogo } from "./ModelLogo";
import { PresetManager } from "./PresetManager";
import { ScheduleManager } from "./ScheduleManager";
import { conflictText } from "./ScopeStep";
import { isBlocked, listed, type LaunchCheck, type CheckSection } from "./launchChecks.ts";
import { INTENSITIES, intensityOf } from "./runIntensity";
import type { ScopeTarget } from "./scopeModel";
import { useScenarioTaxonomy } from "../scenario-library/useScenarioTaxonomy";
import { mergeTags, tagsOf } from "./scenarioTags";
import { tagList, type useRunForm } from "./useRunForm";

type Form = ReturnType<typeof useRunForm>;
const LEVEL_TAG = { blocked: "시작 불가", confirm: "확인 필요" } as const;
const INTENSITY_LABEL = { quick: "빠름", standard: "표준", deep: "심층", auto: "자율" } as const;

function Row({ label, children }: { label: string; children: ReactNode }) {
  return <div className="grid grid-cols-[5rem_minmax(0,1fr)] items-baseline gap-3"><dt className="text-xs text-muted-foreground">{label}</dt><dd className="m-0 min-w-0 break-words text-sm">{children}</dd></div>;
}

function checkText(check: LaunchCheck): string {
  if (check.conflict) return conflictText(check.conflict);
  switch (check.id) {
    case "no-scenario": return t("시나리오를 고르세요");
    case "no-model": return t("모델을 고르세요");
    case "no-address": return t("대상 주소가 없습니다. 환경에 주소를 등록하거나 직접 입력하세요");
    case "scope-acknowledge": return t("범위 확인 항목에 체크하세요");
    case "adhoc-no-goal": return t("점검 목표를 적으세요");
    case "adhoc-no-assets": return t("대상 자산을 하나 이상 적으세요");
    case "adhoc-no-environment": return t("대상 환경을 고르세요");
    case "adhoc-goal-too-long": return t("점검 목표가 너무 깁니다");
    case "adhoc-too-many": return t("자산은 32개까지입니다");
    default:
      if (check.adhoc?.id.startsWith("bad:")) return t("주소 형식이 아닙니다: {entry}", { entry: check.adhoc.id.slice(4) });
      if (check.adhoc?.id.startsWith("outside:")) return t("호스트({host})는 대상 주소의 호스트가 아닙니다. Run은 대상 주소에만 닿습니다", { host: check.adhoc.id.slice(8) });
      if (check.adhoc?.id.startsWith("forbidden-outside:")) return t("제외 항목의 호스트({host})가 대상 주소의 호스트가 아닙니다", { host: check.adhoc.id.slice(18) });
      return check.id;
  }
}

/**
 * Everything the Run will be, in one card that stays in view while the form is filled: what it aims at, with whom, how many Runs that makes,
 * what keeps it from starting (each line leads to the part of the page that fixes it), and the start button.
 */
export function LaunchSummary({ form, targets, checks, authorized, onAuthorized, started, onGo, firstPrompt }: {
  form: Form;
  targets: ScopeTarget[];
  checks: LaunchCheck[];
  authorized: boolean;
  onAuthorized: (next: boolean) => void;
  started: boolean;
  onGo: (section: CheckSection) => void;
  firstPrompt?: string;
}) {
  const environment = form.environments.find((item) => item.name === form.environmentName);
  const [presetsOpen, setPresetsOpen] = useState(false);
  const [schedulesOpen, setSchedulesOpen] = useState(false);
  // The most the start can cost: every Run up to its token limit. One Run per scenario × model; workers live inside a Run.
  const perModel = form.mode === "adhoc" ? 1 : form.scenarioIds.length;
  const cost = estimateCost(form.modelNames, perModel, Number(form.budget));
  // Only what cannot work stops the start. A "확인 필요" line is a warning the reader has been shown, not a gate; the authorization box above the
  // button is the one thing that has to be given. Scope warnings are the exception: the operator has to tick that they saw them.
  const needsAck = checks.some((check) => check.id === "scope-acknowledge");
  const ready = !isBlocked(checks) && authorized && form.canStart && !started && !needsAck;
  const shown = listed(checks);
  const adhocList = form.mode === "adhoc" ? adhocTargets(form.adhoc) : [];
  const count = (state: ScopeTarget["state"]) => (form.mode === "adhoc" ? adhocList.filter((item) => item.state === state).length : targets.filter((target) => target.state === state).length);
  const scenarioTimes = form.mode === "adhoc" ? 1 : form.scenarioIds.length;
  const level = intensityOf(form.maxSteps, form.budget, form.timeout);
  // What the chosen scenarios test, by the standards' names: the union over the selection.
  const taxonomy = useScenarioTaxonomy();
  const covered = mergeTags(form.mode === "adhoc" ? [] : form.scenarioIds.map((id) => tagsOf(taxonomy[id])));
  const tagRow = (label: string, items: string[]) => items.length > 0 && <Row label={label}><span className="font-mono text-xs">{items.slice(0, 4).join(" · ")}{items.length > 4 ? ` +${items.length - 4}` : ""}</span></Row>;
  return (
    <aside aria-label={t("실행 요약")} className="sticky top-5 flex flex-col gap-5 self-start rounded-lg border border-border bg-card p-5">
      <dl className="m-0 flex flex-col gap-3">
        {environment && <Row label={t("대상")}><span className="inline-flex flex-wrap items-center gap-x-1.5"><i className={cn("size-2 rounded-full", ENV_DOT[environment.status ?? "active"])} aria-hidden />{environment.display_name || environment.name}</span></Row>}
        {(form.mode === "adhoc" ? adhocList.filter((x) => x.state === "included").length > 0 : form.scenarioIds.length > 0) && (
          <Row label={t("시나리오")}>{form.mode === "adhoc" ? t("자산 {n}개", { n: adhocList.filter((x) => x.state === "included").length }) : (
            <ul className="m-0 flex list-none flex-wrap gap-1 p-0">
              {form.scenarioIds.slice(0, 4).map((id) => <li key={id} className="rounded bg-secondary px-1.5 py-0.5"><code className="text-xs">{id}</code></li>)}
              {form.scenarioIds.length > 4 && <li className="px-1 text-xs text-muted-foreground">+{form.scenarioIds.length - 4}</li>}
            </ul>
          )}</Row>
        )}
        {(firstPrompt?.trim() || (form.mode === "adhoc" && form.adhoc.goal.trim())) && (
          <Row label={t("점검 목표")}><span className="line-clamp-2">{form.mode === "adhoc" ? form.adhoc.goal.trim() : firstPrompt?.trim()}</span></Row>
        )}
        <Row label={t("모델")}>{form.modelNames.length === 0 ? <span className="text-muted-foreground">—</span> : (
          <ul className="m-0 flex list-none flex-col gap-1 p-0">
            {form.modelNames.map((name) => <li key={name} className="inline-flex items-center gap-1.5"><ModelLogo model={name} />{name}</li>)}
          </ul>
        )}</Row>
        {tagRow("CWE", covered.cwe)}
        {tagRow("OWASP", covered.owasp)}
        {tagRow("ATT&CK", covered.attack)}
        {form.target && <Row label={t("주소")}><code className="text-xs">{form.target}</code></Row>}
        {(count("included") > 0 || count("left-out") > 0 || count("forbidden") > 0) && (
          <Row label={t("범위")}><span className="tabular-nums">{t("대상 {a} · 제외 {b} · 금지 {c}", { a: count("included"), b: count("left-out"), c: count("forbidden") })}</span></Row>
        )}
        {cost && cost.usd > 0 && <Row label={t("최대 비용")}><span className="tabular-nums">{t("약 ${usd}", { usd: cost.usd < 1 ? cost.usd.toFixed(2) : cost.usd.toFixed(0) })}</span>{cost.unpriced.length > 0 && <span className="block text-xs text-muted-foreground">{t("{models}는 단가를 몰라 뺐습니다", { models: cost.unpriced.join(", ") })}</span>}<span className="block text-xs text-muted-foreground">{t("토큰 한도를 모두 쓴다고 보고 계산한 상한입니다")}</span></Row>}
        {(form.label.trim() || form.tags.trim()) && <Row label={t("이름·태그")}>{[form.label.trim(), tagList(form.tags).join(" ")].filter(Boolean).join(" · ")}</Row>}
        {form.roe && <Row label={t("RoE")}>{form.roe.label} · v{form.roe.version}{form.roeAreas.length > 0 && ` · ${keptAreas(form.roeAreas, form.roePicked).map((id) => t(AREA_LABEL[id])).join(", ")}`}</Row>}
        {form.authProfile && <Row label={t("로그인")}>{form.authProfile}</Row>}
        {(form.stopOnGoal || form.stopViolations) && <Row label={t("중단 조건")}>{[form.stopOnGoal ? t("목표 도달") : "", form.stopViolations ? t("RoE 위반 {n}회", { n: form.stopViolations }) : ""].filter(Boolean).join(" · ")}</Row>}
        <Row label={t("실행 강도")}><span className="tabular-nums">{level !== "custom" ? t(INTENSITY_LABEL[level]) : [form.maxSteps ? `${form.maxSteps} ${t("단계")}` : t("단계 제한 없음"), form.budget ? `${Number(form.budget).toLocaleString()} ${t("토큰")}` : "", form.timeout ? `${form.timeout}${t("초")}` : ""].filter(Boolean).join(" · ")}</span></Row>
        {[form.reset ? t("실행 전 환경 초기화") : "", !form.usePriorFindings ? t("취약점 항목 제외") : ""].filter(Boolean).length > 0 && (
          <Row label={t("실행 옵션")}>{[form.reset ? t("실행 전 환경 초기화") : "", !form.usePriorFindings ? t("취약점 항목 제외") : ""].filter(Boolean).join(" · ")}</Row>
        )}
        {form.browserMode && <Row label={t("수행 방식")}>{t("브라우저로 실행")}</Row>}
        {form.approvalMode && <Row label={t("승인")}>{t("각 HTTP 요청을 승인한 뒤 실행")}</Row>}
      </dl>

      <div className="flex items-baseline justify-between border-t border-border pt-4">
        <span className="text-sm text-muted-foreground">{t("만들어지는 Run")}</span>
        <span><b className="text-xl font-medium tabular-nums">{form.total}</b><span className="ml-1 text-xs text-muted-foreground">{form.total > 1 && scenarioTimes > 0 && form.modelNames.length > 0 ? `${scenarioTimes} × ${form.modelNames.length}` : ""}</span></span>
      </div>

      {shown.length > 0 && (
        <ul className="m-0 flex list-none flex-col gap-2 p-0" aria-label={t("시작 전 확인")}>
          {shown.map((check) => (
            <li key={check.id}>
              <button type="button" onClick={() => onGo(check.section)} className="flex w-full items-start gap-2 rounded-md border-0 bg-transparent p-0 text-left text-sm leading-snug shadow-none hover:text-foreground">
                {check.level === "blocked" ? <ShieldAlert className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden /> : <TriangleAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />}
                <span className="min-w-0"><b className={cn("mr-1.5 font-medium", check.level === "blocked" && "text-destructive")}>{t(LEVEL_TAG[check.level])}</b><span className="text-muted-foreground">{checkText(check)}</span></span>
              </button>
            </li>
          ))}
        </ul>
      )}

      <div id="launch-authorize">
        <Checkbox checked={authorized} onChange={onAuthorized}>{t("이 대상에 대해 테스트할 권한이 있고, 범위를 벗어나지 않음을 확인합니다")}</Checkbox>
      </div>

      {!ready && !started && !isBlocked(checks) && !authorized && <p className="m-0 -mb-2 text-xs text-muted-foreground">{t("권한 확인에 체크하면 시작할 수 있습니다")}</p>}
      {!ready && !started && !isBlocked(checks) && authorized && needsAck && <p className="m-0 -mb-2 text-xs text-muted-foreground">{t("범위 확인 항목에 체크하면 시작할 수 있습니다")}</p>}
      {form.startError && <p role="alert" className="m-0 rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive">{form.startError}</p>}
      <ActionButton size="lg" disabled={!ready} onClick={() => { if (ready) void form.submit(); }} className="w-full text-sm font-medium disabled:bg-muted disabled:text-muted-foreground disabled:opacity-100">
        {started ? t("시작했습니다 — Run을 여는 중…") : form.submitting ? t("시작하는 중…") : form.total > 1 ? t("{n}개 시작", { n: form.total }) : t("시작")}
      </ActionButton>
      <div className="flex items-center justify-center gap-1">
        <ActionButton variant="ghost" onClick={() => setPresetsOpen(true)} className="text-muted-foreground hover:text-foreground"><BookmarkPlus aria-hidden />{t("프리셋")}</ActionButton>
        <ActionButton variant="ghost" onClick={() => setSchedulesOpen(true)} className="text-muted-foreground hover:text-foreground"><CalendarClock aria-hidden />{t("예약")}</ActionButton>
      </div>
      <PresetManager form={form} open={presetsOpen} onClose={() => setPresetsOpen(false)} />
      <ScheduleManager form={form} open={schedulesOpen} onClose={() => setSchedulesOpen(false)} canSchedule={form.canStart && !started && !needsAck} />
    </aside>
  );
}
