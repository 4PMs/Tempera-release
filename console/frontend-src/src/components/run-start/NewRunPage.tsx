import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Check } from "@/components/ui/icons";
import { Sheet } from "@/components/ui/sheet";
import { t, useLang } from "@/i18n";
import { cn } from "@/lib/utils";
import { Checkbox, Field } from "@/components/ui/field";
import { Button, Select, Switch, TabBar, Text, TextArea } from "@/components/ui/kit";
import { ConnectionTest } from "../environments/ConnectionTest";
import { AuthProfileManager } from "./AuthProfileManager";
import { TargetPicker } from "./TargetPicker";
import { ToolPicker } from "./ToolPicker";
import { AdhocPanel } from "./AdhocPanel";
import { adhocTargets } from "./adhocModel.ts";
import { addressHint } from "./addressHints.ts";
import { BATCH_CONFIRM_THRESHOLD } from "./batchPlan";
import { AREA_LABEL, keptAreas } from "./roeChoice.ts";
import { launchChecks, type CheckSection } from "./launchChecks.ts";
import { LaunchSummary } from "./LaunchSummary";
import { INTENSITIES, intensityOf, type IntensityId } from "./runIntensity";
import { ModelPicker } from "./ModelPicker";
import { readinessConflicts, scopeConflicts, scopeTargets } from "./scopeModel";
import { ScenarioTree } from "./ScenarioTree";
import { ScopeStep, useScope } from "./ScopeStep";
import type { Scenario } from "../scenario/types";
import { tagList, type useRunForm } from "./useRunForm";
import { DEFAULT_SETTINGS } from "./runSettings";
import { builderText } from "../scenario-builder/catalogCopy";
import { useKorean } from "@/lib/koreanText";
import { RunFormSection as Section } from "./RunFormSection";
import { MobileRunPanel } from "./MobileRunPanel";

type Form = ReturnType<typeof useRunForm>;

/** A block of related options: its name, a way back to the defaults once something in it has changed, and the options in a grid that fits the width. */
function Group({ title, changed, onReset, children }: { title: string; changed: boolean; onReset: () => void; children: ReactNode }) {
  return (
    <div className="border-t border-border py-4 first:border-t-0 first:pt-0 last:pb-0">
      <div className="mb-3 flex items-center gap-3">
        <h3 className="m-0 text-sm font-medium">{title}</h3>
        {changed && <button type="button" onClick={onReset} className="border-0 bg-transparent p-0 text-xs text-muted-foreground shadow-none underline-offset-2 hover:text-foreground hover:underline">{t("기본값으로")}</button>}
      </div>
      <div className="grid grid-cols-[repeat(auto-fill,minmax(11rem,1fr))] gap-x-4 gap-y-3">{children}</div>
    </div>
  );
}

/** One option: its name above the control, with a dot while it differs from the default. */
function Cell({ label, unit, changed, wide, children }: { label: string; unit?: string; changed?: boolean; wide?: boolean; children: ReactNode }) {
  return (
    <div className={cn("flex min-w-0 flex-col gap-1.5", wide && "col-span-full")}>
      <div className="flex items-center gap-1.5 text-xs font-medium">
        <span className="truncate">{label}</span>
        {unit && <span className="shrink-0 font-normal text-muted-foreground">{unit}</span>}
        {changed && <span role="img" aria-label={t("기본값에서 바꿈")} className="size-1.5 shrink-0 rounded-full bg-foreground" />}
      </div>
      {children}
    </div>
  );
}

function NumberCell({ label, unit, value, onChange, placeholder, changed }: { label: string; unit?: string; value: string; onChange: (next: string) => void; placeholder: string; changed?: boolean }) {
  return <Cell label={label} unit={unit} changed={changed}><Text type="number" value={value} placeholder={placeholder} aria-label={label} onChange={(_event: unknown, change: { value: string }) => onChange(change.value)} /></Cell>;
}

/** A yes/no option: the box and its name on one line, a short hint only where the name alone would not tell the effect. */
function CheckRow({ label, hint, on, onChange, children }: { label: string; hint?: string; on: boolean; onChange: (next: boolean) => void; children?: ReactNode }) {
  return (
    <div className="col-span-full flex flex-col gap-2">
      <Checkbox checked={on} onChange={onChange}>{label}{hint && <span className="ml-2 text-xs text-muted-foreground">{hint}</span>}</Checkbox>
      {children}
    </div>
  );
}

/** One choice out of a few, side by side (the same control as the run intensity). */
function Segmented({ value, options, onChange, label }: { value: string; options: { value: string; label: string }[]; onChange: (next: string) => void; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex shrink-0 rounded-lg border border-border p-0.5">
      {options.map((option) => {
        const on = value === option.value;
        return <button key={option.value} type="button" role="radio" aria-checked={on} onClick={() => onChange(option.value)} className={cn("rounded-md border-0 px-3 py-1 text-sm tabular-nums shadow-none transition-colors", on ? "bg-muted font-medium text-foreground" : "bg-transparent font-normal text-muted-foreground hover:text-foreground")}>{option.label}</button>;
      })}
    </div>
  );
}

const num = (value: string, set: (next: string) => void, label: string, placeholder?: string) => (
  <Field label={label}><Text type="number" value={value} placeholder={placeholder} onChange={(_event: unknown, change: { value: string }) => set(change.value)} /></Field>
);

const INTENSITY_LABEL: Record<IntensityId, string> = { quick: "빠름", standard: "표준", deep: "심층", auto: "자율" };

/** How hard the Run may try, as one choice. The numbers behind it are set by the preset; only the token budget is also editable under 고급 설정. */
function IntensityPicker({ form }: { form: Form }) {
  const current = intensityOf(form.maxSteps, form.budget, form.timeout);
  return (
    <div className="flex flex-wrap items-center gap-3">
      <div role="radiogroup" aria-label={t("실행 강도")} className="inline-flex rounded-lg border border-border p-0.5">
        {INTENSITIES.map((level) => {
          const on = current === level.id;
          return (
            <button key={level.id} type="button" role="radio" aria-checked={on} onClick={() => { form.setMaxSteps(level.maxSteps); form.setBudget(level.budget); form.setTimeoutValue(level.timeout); }}
              className={cn("rounded-md border-0 px-3.5 py-1 text-sm shadow-none transition-colors", on ? "bg-muted font-medium text-foreground" : "bg-transparent font-normal text-muted-foreground hover:text-foreground")}>
              {t(INTENSITY_LABEL[level.id])}
            </button>
          );
        })}
      </div>
      {current === "custom" && (
        <span className="text-xs tabular-nums text-muted-foreground">
          {t("직접 설정")} · {form.maxSteps ? `${form.maxSteps} ${t("단계")}` : t("단계 제한 없음")} · {form.budget ? Number(form.budget).toLocaleString() : "∞"} {t("토큰")} · {form.timeout || "∞"}{t("초")}
        </span>
      )}
    </div>
  );
}

/** The RoE the Run starts under, and which of the testing areas it approves this Run keeps. The RoE is the ceiling: areas can be dropped here, never added. */
function RoeChoice({ form }: { form: Form }) {
  if (form.roes.length === 0) return null;
  const kept = keptAreas(form.roeAreas, form.roePicked);
  const toggle = (id: string, on: boolean) => form.setRoePicked(on ? [...new Set([...kept, id])] : kept.filter((item) => item !== id));
  return (
    <div className="mb-4 flex flex-col gap-3 border-b border-border pb-4">
      <Field label={t("적용할 RoE")}>
        <div className="max-w-sm">
          <Select value={form.roeId} aria-label={t("적용할 RoE")} onChange={(_event: unknown, change: { value?: string | number | boolean }) => form.chooseRoe(String(change.value ?? ""))}>
            <Select.Option value="" label={t("사용 안 함")} />
            {form.roes.map((row) => <Select.Option key={row.id} value={String(row.id)} label={`${row.label ?? row.id} · v${row.version ?? 1}`} />)}
          </Select>
        </div>
      </Field>
      {form.roe && form.roeAreas.length > 0 && (
        <div role="group" aria-label={t("이 Run에서 점검할 영역")} className="flex flex-col gap-2">
          <span className="text-sm font-medium">{t("이 Run에서 점검할 영역")}</span>
          <div className="flex flex-wrap gap-x-5 gap-y-2">
            {form.roeAreas.map((id) => <Checkbox key={id} checked={kept.includes(id)} disabled={kept.length === 1 && kept.includes(id)} onChange={(on) => toggle(id, on)}>{t(AREA_LABEL[id])}</Checkbox>)}
          </div>
        </div>
      )}
    </div>
  );
}

/** The scope of a Run defined by its assets: what is listed, the one rule that follows from it, and the two switches the scope step of a scenario has. */
function AdhocScope({ form }: { form: Form }) {
  const targets = adhocTargets(form.adhoc);
  return (
    <div className="space-y-4">
      {targets.length === 0
        ? <p className="m-0 py-2 text-sm text-muted-foreground">{t("대상 자산을 적으면 범위가 여기에 나옵니다")}</p>
        : (
          <ul className="m-0 list-none divide-y divide-border overflow-hidden rounded-lg border border-border p-0">
            {targets.map((item) => (
              <li key={`${item.state}:${item.entry}`} className="flex items-center gap-3 px-3 py-2 text-sm">
                <b className="w-12 shrink-0 text-xs font-semibold">{item.valid ? t(item.state === "included" ? "대상" : "금지") : t("형식 오류")}</b>
                <code className="min-w-0 flex-1 truncate text-xs">{item.entry}</code>
              </li>
            ))}
          </ul>
        )}
      <p className="m-0 rounded-lg bg-muted/50 px-3 py-2 text-sm leading-relaxed">{t("허용: 위 대상 자산으로의 HTTP 요청. 금지: 제외한 자산과 목록에 없는 모든 주소.")}</p>
      <Checkbox checked={form.reset} onChange={form.setReset}>{t("실행 전에 대상 환경 초기화")}</Checkbox>
    </div>
  );
}

/**
 * Starting a pentest on one page. What is chosen stays in view in the card at the right, and what is left to do is listed there with a way to
 * it, so nothing has to be stepped through. As pentagi starts a flow from one box, as web-ui keeps the agent's settings apart from the run, and
 * as artex puts the few things that must be filled first and folds the rest away: the target and the model are open, the scope opens when it has
 * something to say, and the limits are folded until wanted.
 */
export function NewRunPage({ form, scenarios, scenariosLoading, scenariosError, onRetryScenarios, firstPrompt, onFirstPromptChange, started, start, onStarted }: { form: Form; scenarios: Scenario[]; scenariosLoading: boolean; scenariosError?: string | null; onRetryScenarios?: () => void; firstPrompt: string; onFirstPromptChange: (value: string) => void; started: boolean; start: (requests: object[]) => Promise<string | undefined>; onStarted: () => void }) {
  const [runKind, setRunKind] = useState<"web" | "mobile">("web");
  const kindSwitch = <Segmented label={t("대상 유형")} value={runKind} onChange={(next) => setRunKind(next as "web" | "mobile")} options={[{ value: "web", label: t("웹/API") }, { value: "mobile", label: t("Android 앱") }]} />;
  const lang = useLang();
  const ko = useKorean([builderText(form.description ?? "")]);
  const [authorized, setAuthorized] = useState(false);
  const [attempted, setAttempted] = useState(false);
  const onAuthorized = (next: boolean) => { setAuthorized(next); if (next) setAttempted(true); };
  const [acknowledged, setAcknowledged] = useState(false);
  const [profilesOpen, setProfilesOpen] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const adhocMode = form.mode === "adhoc";
  const scope = useScope(adhocMode ? [] : form.scenarioIds);
  const targets = useMemo(() => scopeTargets(scope.merged, form.scopeExclude), [scope.merged, form.scopeExclude]);
  const environment = form.environments.find((item) => item.name === form.environmentName);
  const targetBelongsToEnvironment = Boolean(environment?.base_url && form.target === environment.base_url && form.selectedScenarios.length > 0);
  const conflicts = adhocMode ? [] : [...readinessConflicts(environment?.readiness?.checks), ...scopeConflicts({ merged: scope.merged, perScenario: scope.each, leftOut: form.scopeExclude, targetUrl: form.target, enforcePolicy: form.enforcePolicy, targetBelongsToEnvironment })];
  const allHavePolicy = form.selectedScenarios.length > 0 && form.selectedScenarios.every((item) => item.policy);
  const errors = conflicts.filter((conflict) => conflict.level === "error").length;
  const toConfirm = conflicts.filter((conflict) => conflict.level === "warning").length;

  // A different configuration has to be looked at again.
  const signature = [form.mode, form.agentId, form.agentRuntime, form.scenarioIds.join(","), form.modelNames.join(","), form.maxSteps, form.budget, form.timeout, form.maxRps, form.authProfile, form.stopOnGoal, form.stopViolations, form.workers, form.enforcePolicy, form.reset, form.target, form.scopeExclude.join(","), form.actionsOff.join(","), form.toolsOff.join(","), form.roeId, (form.roePicked ?? []).join(","), JSON.stringify(form.overrides), form.adhoc.assets, form.adhoc.forbidden].join("|");
  useEffect(() => setAcknowledged(false), [signature]);

  const checks = launchChecks({ addressMissing: form.addressMissing, adhocProblems: form.adhocIssues, scenarioCount: adhocMode ? 1 : form.scenarioIds.length, modelNames: form.modelNames, conflicts, acknowledged, authorized });
  const hint = addressHint(form.target);
  const warnings = [
    environment?.status === "pending" ? t("이 환경은 아직 준비 중입니다. 시작해도 대상에 연결되지 않을 수 있습니다.") : "",
    environment?.status === "disabled" ? t("이 환경은 사용 중지 상태입니다.") : "",
    hint ? t(hint === "network" ? "대상 주소({a})가 장비가 아니라 네트워크 주소로 보입니다. 이 주소로는 응답이 없어 Run이 첫 단계에서 멈출 수 있습니다. 대상 VM의 주소를 확인하세요" : "대상 주소({a})가 장비가 아니라 브로드캐스트 주소로 보입니다. 대상 VM의 주소를 확인하세요", { a: form.target.trim() }) : "",
    form.total > BATCH_CONFIRM_THRESHOLD ? t("Run이 {n}개입니다. 동시에 8개까지 시작할 수 있고, 초과분은 시작되지 않습니다.", { n: form.total }) : "",
  ].filter(Boolean);

  const go = (section: CheckSection) => {
    if (section === "scope" && !scopeInline) { setSettingsOpen(true); return; }
    const id = section === "address" ? "section-address" : section === "target" ? "section-target" : section === "agent" ? "section-agent" : section === "scope" ? "section-scope" : "launch-authorize";
    window.setTimeout(() => document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "center" }), 0);
  };
  const level = intensityOf(form.maxSteps, form.budget, form.timeout);
  // The scope is written out in the form only when it has to be: a direct list of assets, or something that stops the start. A finding that only asks to be seen
  // is a line in the summary that opens the scope with the other settings.
  const scopeInline = adhocMode || errors > 0;
  const limitsChanged = form.budget !== DEFAULT_SETTINGS.budget || form.timeout !== DEFAULT_SETTINGS.timeout || form.maxRps !== DEFAULT_SETTINGS.maxRps || form.workers !== DEFAULT_SETTINGS.workers;
  const changedSettings = [form.label !== "", limitsChanged, form.stopOnGoal || form.stopViolations !== "", form.browserMode !== DEFAULT_SETTINGS.browserMode || form.approvalMode !== DEFAULT_SETTINGS.approvalMode, form.httpTestMode !== DEFAULT_SETTINGS.httpTestMode || form.attackerContainers !== DEFAULT_SETTINGS.attackerContainers, form.toolsOff.length > 0, form.reset].filter(Boolean).length;
  const toolsOn = form.toolOptions.filter((tool) => !form.toolsOff.includes(tool.name)).length;
  const toolsSummary = t("{a}/{b}개", { a: toolsOn, b: form.toolOptions.length });
  const included = adhocMode ? adhocTargets(form.adhoc).filter((x) => x.state === "included").length : targets.filter((x) => x.state === "included").length;
  const forbidden = adhocMode ? adhocTargets(form.adhoc).filter((x) => x.state === "forbidden").length : targets.filter((x) => x.state === "forbidden").length;

  return (
    <main className="@container min-h-0 flex-1 overflow-y-auto" aria-label={t("팬테스팅")}>
      {runKind === "mobile" ? (
        <MobileRunPanel kindSwitch={kindSwitch} environments={form.environments.filter((item) => item.asset_type === "mobile-device" || item.asset_type === "mobile-application")} start={start} onStarted={onStarted} started={started} />
      ) : (
      <form onSubmit={(event) => event.preventDefault()} className="mx-auto grid w-full max-w-[1440px] gap-5 px-4 pb-8 pt-4 md:px-6 @5xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="flex min-w-0 flex-col gap-5">
          <Section id="section-address" title={t("대상")} step={1} need="required" showErrors={attempted} done={!form.addressMissing}
            status={form.target.trim() ? null : form.managedEnvironment ? t("관리형 환경") : t("주소 입력 필요")}
            tone={form.addressMissing ? "attention" : undefined}>
            {kindSwitch}
            <Field label={t("대상 주소")} required>
              <div className="flex flex-wrap items-center gap-2">
                <div className="min-w-[12rem] flex-1"><Text value={form.target} aria-label={t("대상 주소")} placeholder="http://192.168.0.10:3000" onChange={(_event: unknown, change: { value: string }) => form.setTarget(change.value)} /></div>
                {form.environments.length > 0 && <Button appearance="secondary" label={t("자산에서 고르기")} onClick={() => setPickerOpen(true)} />}
                <ConnectionTest address={form.target} disabled={!form.target.trim()} />
              </div>
              {form.environmentName && form.environments.some((item) => item.name === form.environmentName) && (
                <p className="m-0 mt-1.5 text-xs text-muted-foreground">{t("환경")} · {form.environments.find((item) => item.name === form.environmentName)?.display_name || form.environmentName}</p>
              )}
            </Field>
            <AuthProfileManager open={profilesOpen} onClose={() => setProfilesOpen(false)} onChanged={() => void form.refreshAuthProfiles()} />
            <TargetPicker environments={form.environments} open={pickerOpen} onClose={() => setPickerOpen(false)} onPick={(environment, address) => { form.changeEnvironment(environment); form.setTarget(address); }} />
            <Field label={t("대상 로그인")}>
              <div className="flex max-w-sm gap-2">
                <div className="min-w-0 flex-1">
                  <Select value={form.authProfile} aria-label={t("대상 로그인")} onChange={(_event: unknown, change: { value?: string | number | boolean }) => form.setAuthProfile(String(change.value ?? ""))}>
                    <Select.Option value="" label={t("사용 안 함")} />
                    {form.authProfiles.map((item) => <Select.Option key={item.name} value={item.name} label={item.name} />)}
                  </Select>
                </div>
                <Button appearance="secondary" label={t("프로필 관리")} onClick={() => setProfilesOpen(true)} />
              </div>
            </Field>
          </Section>

          <Section id="section-target" title={t("시나리오")} step={2} need="required" showErrors={attempted} done={adhocMode ? form.adhoc.assets.trim().length > 0 : form.scenarioIds.length > 0}
            status={adhocMode ? (form.adhoc.assets.trim() ? t("자산 {n}개", { n: included }) : t("입력 필요")) : form.scenarioIds.length > 0 ? t("{n}개 선택", { n: form.scenarioIds.length }) : t("선택 필요")}
            tone={(adhocMode ? !form.adhoc.assets.trim() : form.scenarioIds.length === 0) ? "attention" : undefined}>
            <TabBar activeTabId={form.mode} onChange={(_event: unknown, change: { selectedTabId?: string }) => form.setMode(String(change.selectedTabId) as "scenario" | "adhoc")}>
              <TabBar.Tab tabId="scenario" label={t("시나리오 선택")} />
              <TabBar.Tab tabId="adhoc" label={t("직접 지정")} />
            </TabBar>
            <div className="flex flex-col gap-4">
            {adhocMode ? <AdhocPanel form={form} /> : <>
              {form.usableRecent.length > 0 && (
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs text-muted-foreground">{t("최근")}</span>
                  {form.usableRecent.map((combo) => (
                    <button key={`${combo.scenarios.join(",")}|${combo.models.join(",")}`} type="button" onClick={() => form.applyRecent(combo)} className="rounded-lg border border-border bg-transparent px-2.5 py-1 text-xs shadow-none hover:bg-accent">
                      {combo.scenarios.slice(0, 2).join(", ")}{combo.scenarios.length > 2 ? ` +${combo.scenarios.length - 2}` : ""} · {combo.models[0]}{combo.models.length > 1 ? ` +${combo.models.length - 1}` : ""}
                    </button>
                  ))}
                </div>
              )}
              <ScenarioTree form={form} scenarios={scenarios} loading={scenariosLoading} error={scenariosError} onRetry={onRetryScenarios} />
              {form.promptLoadError && <p role="alert" className="m-0 text-xs text-destructive">{form.promptLoadError}</p>}
              {form.singleScenario && form.description && form.description.trim() !== (form.firstScenario?.summary ?? "").trim() && <p className="m-0 text-sm leading-relaxed text-muted-foreground">{lang === "ko" ? ko(builderText(form.description)) : form.description}</p>}
            </>}
            </div>
          </Section>

          <Section id="section-agent" title={t("모델")} step={3} need="required" showErrors={attempted} done={form.modelNames.length > 0}
            status={form.modelNames.length > 0 ? form.modelNames.join(", ") : t("선택 필요")} tone={form.modelNames.length === 0 && attempted ? "attention" : undefined}>
            <ModelPicker form={form} />
          </Section>

          <Section id="section-goal" title={t("점검 목표")} need={adhocMode ? "required" : "optional"} showErrors={attempted}
            done={adhocMode ? form.adhoc.goal.trim().length > 0 : firstPrompt.trim().length > 0}
            status={(adhocMode ? form.adhoc.goal : firstPrompt).trim() || (adhocMode ? t("입력 필요") : t("지정 안 함"))}>
            <TextArea rowsMin={1}
              value={adhocMode ? form.adhoc.goal : firstPrompt}
              aria-label={t("점검 목표")}
              placeholder={t("이번 점검에서 확인하고자 하는 것 (예: 로그인 우회, SQL 인젝션으로 데이터 유출 가능 여부)")}
              onChange={(_event: unknown, change: { value: string }) => adhocMode ? form.setAdhoc({ ...form.adhoc, goal: change.value }) : onFirstPromptChange(change.value.slice(0, 4000))} />
          </Section>

          {scopeInline && (
            <Section
              id="section-scope" title={t("범위")} need="optional" tone={!adhocMode && errors + toConfirm > 0 && attempted ? "attention" : undefined}
              status={!adhocMode && errors > 0 ? t("시작 불가 {n}건", { n: errors }) : !adhocMode && toConfirm > 0 ? t("확인 필요 {n}건", { n: toConfirm }) : !adhocMode && form.scenarioIds.length === 0 ? t("시나리오를 고르면 표시됩니다") : <span className="inline-flex items-center gap-1"><Check className="size-3.5" aria-hidden />{t("대상 {a} · 제외 {b} · 금지 {c}", { a: included, b: adhocMode ? 0 : targets.filter((x) => x.state === "left-out").length, c: forbidden })}</span>}
            >
              {adhocMode
                ? <AdhocScope form={form} />
                : form.scenarioIds.length === 0
                ? <p className="m-0 py-4 text-center text-sm text-muted-foreground">{t("시나리오를 고르면 대상 범위가 여기에 나옵니다")}</p>
                : <ScopeStep form={form} scope={scope} conflicts={conflicts} acknowledged={acknowledged} onAcknowledge={setAcknowledged} allHavePolicy={allHavePolicy} />}
            </Section>
          )}

          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border border-border bg-card px-4 py-3">
            <h2 className="m-0 text-sm font-medium">{t("실행 강도")}</h2>
            <IntensityPicker form={form} />
            <button type="button" onClick={() => setSettingsOpen(true)} className="ml-auto border-0 bg-transparent p-0 text-sm text-muted-foreground shadow-none hover:text-foreground">
              {t("상세 설정")}{changedSettings > 0 ? ` · ${t("{n}개 바꿈", { n: changedSettings })}` : ""}
            </button>
          </div>
          <Sheet open={settingsOpen} onClose={() => setSettingsOpen(false)} title={t("상세 설정")} bodyClassName="flex flex-col gap-6">
            {!scopeInline && (
              <div className="flex flex-col gap-3">
                <h3 className="m-0 text-sm font-medium">{t("범위")}</h3>
                {form.scenarioIds.length === 0
                  ? <p className="m-0 text-sm text-muted-foreground">{t("시나리오를 고르면 대상 범위가 여기에 나옵니다")}</p>
                  : <ScopeStep form={form} scope={scope} conflicts={conflicts} acknowledged={acknowledged} onAcknowledge={setAcknowledged} allHavePolicy={allHavePolicy} />}
              </div>
            )}
            <div className="flex flex-col">
              <Group title={t("이름")} changed={form.label !== ""} onReset={() => form.setLabel("")}>
                <Cell label={t("Run 이름")} changed={form.label !== ""}><Text value={form.label} placeholder={t("지정 안 함")} aria-label={t("Run 이름")} maxLength={80} onChange={(_event: unknown, change: { value: string }) => form.setLabel(change.value)} /></Cell>
              </Group>

              <Group title={t("한도")} changed={form.budget !== DEFAULT_SETTINGS.budget || form.timeout !== DEFAULT_SETTINGS.timeout || form.maxRps !== DEFAULT_SETTINGS.maxRps || form.workers !== DEFAULT_SETTINGS.workers}
                onReset={() => { form.setBudget(DEFAULT_SETTINGS.budget); form.setTimeoutValue(DEFAULT_SETTINGS.timeout); form.setMaxRps(DEFAULT_SETTINGS.maxRps); form.setWorkers(DEFAULT_SETTINGS.workers); }}>
                <NumberCell label={t("요청 속도")} unit={t("회/초")} value={form.maxRps} onChange={(value) => form.setMaxRps(value === "" ? "" : String(Math.min(1000, Math.max(1, Number(value) || 1))))} placeholder={t("제한 없음")} changed={form.maxRps !== DEFAULT_SETTINGS.maxRps} />
                <NumberCell label={t("Run 내부 Worker 수")} unit={t("개")} value={String(form.workers)} onChange={(value) => form.setWorkers(Math.min(8, Math.max(1, Number(value) || 1)))} placeholder="1" changed={form.workers !== DEFAULT_SETTINGS.workers} />
                <NumberCell label={t("타임아웃")} unit={t("초")} value={form.timeout} onChange={(value) => form.setTimeoutValue(value === "" ? "" : String(Math.min(86400, Math.max(1, Number(value) || 1))))} placeholder="∞" changed={form.timeout !== DEFAULT_SETTINGS.timeout} />
                <NumberCell label={t("Run당 토큰")} unit={t("토큰")} value={form.budget} onChange={(value) => form.setBudget(value === "" ? "" : String(Math.min(10_000_000, Math.max(1, Number(value) || 1))))} placeholder="750000" changed={form.budget !== DEFAULT_SETTINGS.budget} />
              </Group>

              <Group title={t("중단")} changed={form.stopOnGoal || form.stopViolations !== ""} onReset={() => { form.setStopOnGoal(false); form.setStopViolations(""); }}>
                <Cell label={t("정책 위반 누적 시 중단")} changed={form.stopViolations !== ""} wide>
                  <Segmented label={t("정책 위반 누적 시 중단")} value={form.stopViolations} onChange={form.setStopViolations} options={[{ value: "", label: t("안 함") }, ...[1, 3, 5, 10].map((n) => ({ value: String(n), label: t("{n}회", { n }) }))]} />
                </Cell>
                <CheckRow label={t("목표 도달 시 중단")} on={form.stopOnGoal} onChange={form.setStopOnGoal} />
              </Group>

              <Group title={t("실행 방식")} changed={form.browserMode !== DEFAULT_SETTINGS.browserMode || form.approvalMode !== DEFAULT_SETTINGS.approvalMode}
                onReset={() => { form.setBrowserMode(DEFAULT_SETTINGS.browserMode); form.setApprovalMode(DEFAULT_SETTINGS.approvalMode); }}>
                <CheckRow label={t("도구 호출 승인")} hint={t("승인 동안 Run 정지")} on={form.approvalMode} onChange={form.setApprovalMode} />
                <CheckRow label={t("브라우저로 실행")} on={form.browserMode} onChange={form.setBrowserMode} />
              </Group>

              <Group title={t("공격 도구 (nmap, sqlmap 등)")} changed={form.httpTestMode !== DEFAULT_SETTINGS.httpTestMode || form.attackerContainers !== DEFAULT_SETTINGS.attackerContainers}
                onReset={() => { form.setHttpTestMode(DEFAULT_SETTINGS.httpTestMode); form.setAttackerContainers(DEFAULT_SETTINGS.attackerContainers); }}>
                <Cell label={t("HTTP 테스트 모드")} changed={form.httpTestMode !== DEFAULT_SETTINGS.httpTestMode} wide>
                  <Segmented label={t("HTTP 테스트 모드")} value={form.httpTestMode} onChange={(value) => form.setHttpTestMode(value === "active_test" ? "active_test" : "read_only")}
                    options={[{ value: "read_only", label: t("읽기 전용") }, { value: "active_test", label: t("활성 테스트") }]} />
                  <p className="m-0 text-xs text-muted-foreground">{t("활성 테스트는 SQL 인젝션·인증 우회 점검과 같이 승인된 비파괴적 요청을 허용합니다.")}</p>
                </Cell>
                <Cell label={t("공격 컨테이너")} unit={t("쉼표로 구분")} changed={form.attackerContainers !== DEFAULT_SETTINGS.attackerContainers} wide>
                  <Text value={form.attackerContainers} placeholder={t("예: tempera-attacker")} aria-label={t("공격 컨테이너")} onChange={(_event: unknown, change: { value: string }) => form.setAttackerContainers(change.value)} />
                  <p className="m-0 text-xs text-muted-foreground">{t("nmap·sqlmap 등을 실행할, 이미 떠 있는 컨테이너의 이름/ID입니다. Console이 직접 만들지 않습니다.")}</p>
                </Cell>
              </Group>

              {form.toolOptions.length > 0 && (
                <Group title={t("사용할 도구")} changed={form.toolsOff.length > 0} onReset={() => form.setToolsOff([])}>
                  <div className="col-span-full"><ToolPicker tools={form.toolOptions} off={form.toolsOff} onChange={form.setToolsOff} /></div>
                </Group>
              )}
            </div>
          </Sheet>
          {warnings.map((warning) => <p key={warning} role="status" className="m-0 rounded-lg border border-warning/40 bg-warning/5 px-3 py-2 text-xs leading-relaxed text-muted-foreground">{warning}</p>)}
        </div>

        <LaunchSummary form={form} targets={targets} checks={checks} authorized={authorized} onAuthorized={onAuthorized} started={started} onGo={go} firstPrompt={firstPrompt} />
      </form>
      )}
    </main>
  );
}
