import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Check } from "@/components/ui/icons";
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
import { MemoryPreview } from "./MemoryPreview";
import { INTENSITIES, intensityOf, type IntensityId } from "./runIntensity";
import { ModelPicker } from "./ModelPicker";
import { readinessConflicts, scopeConflicts, scopeTargets } from "./scopeModel";
import { ScenarioTree } from "./ScenarioTree";
import { ScopeStep, useScope } from "./ScopeStep";
import type { Scenario } from "../scenario/types";
import { tagList, type useRunForm } from "./useRunForm";
import { builderText } from "../scenario-builder/catalogCopy";
import { useKorean } from "@/lib/koreanText";
import { RunFormSection as Section } from "./RunFormSection";

type Form = ReturnType<typeof useRunForm>;

function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="border-t border-border first:border-t-0">
      <h3 className="m-0 pb-2 pt-4 text-xs font-semibold uppercase tracking-wide text-muted-foreground">{title}</h3>
      <div className="flex flex-col">{children}</div>
    </div>
  );
}

/** One yes/no option of the agent: what it is called, what it does to the Run in a line, and the switch. */
function OptionRow({ title, effect, on, onChange, control, children }: { title: string; effect: string; on?: boolean; onChange?: (next: boolean) => void; control?: ReactNode; children?: ReactNode }) {
  return (
    <div className="flex flex-col gap-3 py-3 first:pt-0 last:pb-0">
      <div className="flex items-start gap-4">
        <div className="min-w-0 flex-1">
          <div className="text-sm font-medium">{title}</div>
          <p className="m-0 mt-0.5 text-xs leading-relaxed text-muted-foreground">{effect}</p>
        </div>
        {control === null ? null : control ?? <Switch selected={Boolean(on)} onClick={(_event: unknown, data: { selected: boolean }) => onChange?.(data.selected)} aria-label={title} className="mt-0.5 shrink-0" />}
      </div>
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

/** A number with its unit beside it, narrow, so the row reads as "name, what it does, how much". */
function UnitInput({ value, onChange, unit, placeholder, label }: { value: string; onChange: (next: string) => void; unit: string; placeholder: string; label: string }) {
  return (
    <div className="flex shrink-0 items-center gap-2">
      <div className="w-24"><Text type="number" value={value} placeholder={placeholder} aria-label={label} onChange={(_event: unknown, change: { value: string }) => onChange(change.value)} /></div>
      <span className="w-10 text-xs text-muted-foreground">{unit}</span>
    </div>
  );
}

/** A text value at the right of a row. */
function TextControl({ value, onChange, placeholder, label, maxLength }: { value: string; onChange: (next: string) => void; placeholder?: string; label: string; maxLength?: number }) {
  return <div className="w-56 shrink-0"><Text value={value} placeholder={placeholder} aria-label={label} maxLength={maxLength} onChange={(_event: unknown, change: { value: string }) => onChange(change.value)} /></div>;
}

const num = (value: string, set: (next: string) => void, label: string, placeholder?: string) => (
  <Field label={label}><Text type="number" value={value} placeholder={placeholder} onChange={(_event: unknown, change: { value: string }) => set(change.value)} /></Field>
);

const INTENSITY_LABEL: Record<IntensityId, string> = { quick: "빠름", standard: "표준", deep: "심층" };

/** How hard the Run may try, as one choice. The three numbers behind it are in the advanced settings. */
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
          <Select value={form.roeId} onChange={(_event: unknown, change: { value?: string | number | boolean }) => form.chooseRoe(String(change.value ?? ""))}>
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
export function NewRunPage({ form, scenarios, scenariosLoading, firstPrompt, onFirstPromptChange, started }: { form: Form; scenarios: Scenario[]; scenariosLoading: boolean; firstPrompt: string; onFirstPromptChange: (value: string) => void; started: boolean }) {
  const lang = useLang();
  const ko = useKorean([builderText(form.description ?? "")]);
  const [authorized, setAuthorized] = useState(false);
  const [attempted, setAttempted] = useState(false);
  const onAuthorized = (next: boolean) => { setAuthorized(next); if (next) setAttempted(true); };
  const [acknowledged, setAcknowledged] = useState(false);
  const [scopeOpen, setScopeOpen] = useState(false);
  const [limitsOpen, setLimitsOpen] = useState(false);
  const [profilesOpen, setProfilesOpen] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [closedSections, setClosedSections] = useState<Set<string>>(new Set());
  const toggleSec = (id: string) => setClosedSections((prev) => { const next = new Set(prev); if (next.has(id)) next.delete(id); else next.add(id); return next; });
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
  const signature = [form.mode, form.agentId, form.agentRuntime, form.scenarioIds.join(","), form.modelNames.join(","), form.maxSteps, form.budget, form.timeout, form.maxRps, form.authProfile, form.stopOnGoal, form.stopViolations, form.runs, form.workers, form.enforcePolicy, form.reset, form.target, form.scopeExclude.join(","), form.actionsOff.join(","), form.adhoc.assets, form.adhoc.forbidden].join("|");
  useEffect(() => setAcknowledged(false), [signature]);
  // The scope opens by itself when it has something that needs the reader.
  useEffect(() => { if (errors + toConfirm > 0) setScopeOpen(true); }, [errors, toConfirm]);

  const checks = launchChecks({ addressMissing: form.addressMissing, adhocProblems: form.adhocIssues, scenarioCount: adhocMode ? 1 : form.scenarioIds.length, modelNames: form.modelNames, conflicts, acknowledged, authorized });
  const hint = addressHint(form.target);
  const warnings = [
    environment?.status === "pending" ? t("이 환경은 아직 준비 중입니다. 시작해도 대상에 연결되지 않을 수 있습니다.") : "",
    environment?.status === "disabled" ? t("이 환경은 사용 중지 상태입니다.") : "",
    hint ? t(hint === "network" ? "대상 주소({a})가 장비가 아니라 네트워크 주소로 보입니다. 이 주소로는 응답이 없어 Run이 첫 단계에서 멈출 수 있습니다. 대상 VM의 주소를 확인하세요" : "대상 주소({a})가 장비가 아니라 브로드캐스트 주소로 보입니다. 대상 VM의 주소를 확인하세요", { a: form.target.trim() }) : "",
    form.total > BATCH_CONFIRM_THRESHOLD ? t("Run이 {n}개입니다. 동시에 8개까지 실행되고 나머지는 대기합니다.", { n: form.total }) : "",
  ].filter(Boolean);

  const go = (section: CheckSection) => {
    if (section === "scope") setScopeOpen(true);
    const id = section === "address" ? "section-address" : section === "target" ? "section-target" : section === "agent" ? "section-agent" : section === "scope" ? "section-scope" : "launch-authorize";
    window.setTimeout(() => document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "center" }), 0);
  };
  const level = intensityOf(form.maxSteps, form.budget, form.timeout);
  const toolsOn = form.toolOptions.filter((tool) => !form.toolsOff.includes(tool.name)).length;
  const toolsSummary = t("{a}/{b}개", { a: toolsOn, b: form.toolOptions.length });
  const included = adhocMode ? adhocTargets(form.adhoc).filter((x) => x.state === "included").length : targets.filter((x) => x.state === "included").length;
  const forbidden = adhocMode ? adhocTargets(form.adhoc).filter((x) => x.state === "forbidden").length : targets.filter((x) => x.state === "forbidden").length;

  return (
    <main className="min-h-0 flex-1 overflow-y-auto" aria-label={t("팬테스팅")}>
      <form onSubmit={(event) => event.preventDefault()} className="mx-auto grid w-full max-w-[1440px] gap-5 px-4 pb-8 pt-4 md:px-6 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="flex min-w-0 flex-col gap-5">
          <Section id="section-goal" title={t("점검 목표")} step={1} need={adhocMode ? "required" : "optional"} showErrors={attempted}
            open={!closedSections.has("goal")} onToggle={() => toggleSec("goal")}
            done={adhocMode ? form.adhoc.goal.trim().length > 0 : firstPrompt.trim().length > 0}
            status={(adhocMode ? form.adhoc.goal : firstPrompt).trim() || (adhocMode ? t("입력 필요") : t("지정 안 함"))}>
            <TextArea rowsMin={1}
              value={adhocMode ? form.adhoc.goal : firstPrompt}
              aria-label={t("점검 목표")}
              placeholder={t("이번 점검에서 확인하고자 하는 것 (예: 로그인 우회, SQL 인젝션으로 데이터 유출 가능 여부)")}
              onChange={(_event: unknown, change: { value: string }) => adhocMode ? form.setAdhoc({ ...form.adhoc, goal: change.value }) : onFirstPromptChange(change.value.slice(0, 4000))} />
          </Section>

          <Section id="section-address" title={t("대상")} step={2} need="required" showErrors={attempted} done={!form.addressMissing}
            open={!closedSections.has("address")} onToggle={() => toggleSec("address")}
            status={form.target.trim() ? <code className="text-xs">{form.target.trim()}</code> : form.managedEnvironment ? t("관리형 환경") : t("주소 입력 필요")}
            tone={form.addressMissing ? "attention" : undefined}>
            <Field label={t("대상 주소")} required>
              <div className="flex items-center gap-2">
                <div className="min-w-0 flex-1"><Text value={form.target} placeholder="http://192.168.0.10:3000" onChange={(_event: unknown, change: { value: string }) => form.setTarget(change.value)} /></div>
                {form.environments.length > 0 && <Button appearance="secondary" label={t("자산에서 고르기")} onClick={() => setPickerOpen(true)} />}
                <ConnectionTest address={form.target} disabled={!form.target.trim()} />
              </div>
              {form.environmentName && form.environments.some((item) => item.name === form.environmentName) && (
                <p className="m-0 mt-1.5 text-xs text-muted-foreground">{t("환경")} · {form.environments.find((item) => item.name === form.environmentName)?.display_name || form.environmentName}</p>
              )}
            </Field>
            <TargetPicker environments={form.environments} open={pickerOpen} onClose={() => setPickerOpen(false)} onPick={(environment, address) => { form.changeEnvironment(environment); form.setTarget(address); }} />
            <Field label={t("대상 로그인")}>
              <div className="flex max-w-sm gap-2">
                <div className="min-w-0 flex-1">
                  <Select value={form.authProfile} onChange={(_event: unknown, change: { value?: string | number | boolean }) => form.setAuthProfile(String(change.value ?? ""))}>
                    <Select.Option value="" label={t("사용 안 함")} />
                    {form.authProfiles.map((item) => <Select.Option key={item.name} value={item.name} label={item.name} />)}
                  </Select>
                </div>
                <Button appearance="secondary" label={t("프로필 관리")} onClick={() => setProfilesOpen(true)} />
              </div>
            </Field>
          </Section>

          <Section id="section-target" title={t("시나리오")} step={3} need="required" showErrors={attempted} done={adhocMode ? form.adhoc.assets.trim().length > 0 : form.scenarioIds.length > 0}
            open={!closedSections.has("target")} onToggle={() => toggleSec("target")}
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
              <ScenarioTree form={form} scenarios={scenarios} loading={scenariosLoading} />
              {form.promptLoadError && <p role="alert" className="m-0 text-xs text-destructive">{form.promptLoadError}</p>}
              {form.singleScenario && form.description && form.description.trim() !== (form.firstScenario?.summary ?? "").trim() && <p className="m-0 text-sm leading-relaxed text-muted-foreground">{lang === "ko" ? ko(builderText(form.description)) : form.description}</p>}
            </>}
            </div>
          </Section>

          <Section id="section-agent" title={t("모델")} step={4} need="required" showErrors={attempted} done={form.modelNames.length > 0}
            open={!closedSections.has("agent")} onToggle={() => toggleSec("agent")}
            status={form.modelNames.length > 0 ? form.modelNames.join(", ") : t("선택 필요")} tone={form.modelNames.length === 0 && attempted ? "attention" : undefined}>
            <ModelPicker form={form} />
          </Section>

          <Section id="section-intensity" title={t("실행 강도")} step={5} need="optional"
            open={!closedSections.has("intensity")} onToggle={() => toggleSec("intensity")}
            status={level === "custom" ? t("직접 설정") : t(INTENSITY_LABEL[level])}>
            <IntensityPicker form={form} />
          </Section>

          <Section
            id="section-scope" title={t("범위")} need="optional" open={scopeOpen} onToggle={() => setScopeOpen(!scopeOpen)} tone={!adhocMode && errors + toConfirm > 0 && attempted ? "attention" : undefined}
            status={!adhocMode && errors > 0 ? t("시작 불가 {n}건", { n: errors }) : !adhocMode && toConfirm > 0 ? t("확인 필요 {n}건", { n: toConfirm }) : !adhocMode && form.scenarioIds.length === 0 ? t("시나리오를 고르면 표시됩니다") : <span className="inline-flex items-center gap-1"><Check className="size-3.5" aria-hidden />{t("대상 {a} · 제외 {b} · 금지 {c}", { a: included, b: adhocMode ? 0 : targets.filter((x) => x.state === "left-out").length, c: forbidden })}</span>}
          >
            {adhocMode
              ? <AdhocScope form={form} />
              : form.scenarioIds.length === 0
              ? <p className="m-0 py-4 text-center text-sm text-muted-foreground">{t("시나리오를 고르면 대상 범위가 여기에 나옵니다")}</p>
              : <ScopeStep form={form} scope={scope} conflicts={conflicts} acknowledged={acknowledged} onAcknowledge={setAcknowledged} allHavePolicy={allHavePolicy} />}
          </Section>

          <Section id="section-limits" title={t("고급 설정")} need="optional" open={limitsOpen} onToggle={() => setLimitsOpen(!limitsOpen)}>
            <div className="flex flex-col">
              <Group title={t("이름·태그")}>
                <div className="flex flex-col divide-y divide-border">
                  <OptionRow title={t("Run 이름")} effect={t("목록에서 이 Run을 알아보기 위한 이름")} control={<TextControl label={t("Run 이름")} value={form.label} onChange={form.setLabel} maxLength={80} placeholder={t("지정 안 함")} />} />
                  <OptionRow title={t("태그")} effect={t("쉼표나 공백으로 구분, 8개까지. 목록 검색에 쓰입니다")} control={<TextControl label={t("태그")} value={form.tags} onChange={form.setTags} placeholder="prod xss" />} />
                </div>
              </Group>

              <Group title={t("실행 한도")}>
                <div className="flex flex-col divide-y divide-border">
                  <OptionRow title={t("최대 단계")} effect={t("에이전트가 밟을 수 있는 단계의 상한. 비우면 단계 수로 제한하지 않고, 목표 달성·정체·토큰 예산·정책·시간 제한에서 멈춥니다")} control={<UnitInput label={t("최대 단계")} value={form.maxSteps} onChange={form.setMaxSteps} unit={t("단계")} placeholder={t("기본")} />} />
                  <OptionRow title={t("Run당 토큰")} effect={t("한 Run이 쓸 수 있는 토큰의 합계. 넘으면 Run이 끝납니다")} control={<UnitInput label={t("Run당 토큰")} value={form.budget} onChange={form.setBudget} unit={t("토큰")} placeholder="20000" />} />
                  <OptionRow title={t("타임아웃")} effect={t("한 Run이 실행될 수 있는 최대 시간")} control={<UnitInput label={t("타임아웃")} value={form.timeout} onChange={form.setTimeoutValue} unit={t("초")} placeholder="∞" />} />
                  <OptionRow title={t("작업당 반복 횟수")} effect={t("각 병렬 작업이 같은 시나리오·모델 조합으로 실행할 Run 수")} control={<UnitInput label={t("작업당 반복 횟수")} value={String(form.runs)} onChange={(value) => form.setRuns(Math.max(1, Number(value) || 1))} unit={t("회")} placeholder="1" />} />
                  <OptionRow title={t("병렬 작업 수")} effect={t("Run을 동시에 몇 개까지 실행할지")} control={<UnitInput label={t("병렬 작업 수")} value={String(form.workers)} onChange={(value) => form.setWorkers(Math.max(1, Number(value) || 1))} unit={t("개")} placeholder="1" />} />
                  <OptionRow title={t("요청 속도")} effect={t("대상으로 가는 요청을 이 속도 이하로 제한합니다. 비우면 제한 없음")} control={<UnitInput label={t("요청 속도")} value={form.maxRps} onChange={form.setMaxRps} unit={t("회/초")} placeholder={t("제한 없음")} />} />
                </div>
              </Group>

              <Group title={t("모델 호출")}>
                <div className="flex flex-col divide-y divide-border">
                  <OptionRow title={t("실행 런타임")} effect={t("에이전트 실행 방식. DeepSeek 모델은 Tempera Agent를 선택하세요")}
                    control={<div className="w-48 shrink-0"><Select value={form.agentRuntime} onChange={(_event: unknown, change: { value?: string | number | boolean }) => form.setAgentRuntime(String(change.value) as typeof form.agentRuntime)}>
                      <Select.Option value="benchmark" label={t("벤치마크 실행기")} />
                      <Select.Option value="tempera_agent" label="Tempera Agent (HTTP·DeepSeek)" />
                    </Select></div>} />
                  <OptionRow title={t("프로바이더")} effect={t("모델을 부르는 서버. 모델을 둘 이상 고르면 모델마다 정해집니다")}
                    control={<div className="w-48 shrink-0"><Select value={form.provider} disabled={form.modelNames.length > 1} onChange={(_event: unknown, change: { value?: string | number | boolean }) => form.setProvider(String(change.value))}>
                      {form.providerInfos.map((item) => <Select.Option key={item.id} value={item.id} label={item.label} />)}
                      {!form.providerInfos.some((item) => item.id === form.provider) && <Select.Option value={form.provider} label={form.provider} />}
                    </Select></div>} />
                  <OptionRow title={t("호출당 토큰")} effect={t("모델 호출 한 번이 만들 수 있는 응답 길이의 상한. 비우면 제한 없음")} control={<UnitInput label={t("호출당 토큰")} value={form.maxTokens} onChange={form.setMaxTokens} unit={t("토큰")} placeholder={t("제한 없음")} />} />
                  <OptionRow title={t("생성 온도")} effect={t("높을수록 응답이 다양해집니다 (0 ~ 2)")} control={<UnitInput label={t("생성 온도")} value={form.temp} onChange={form.setTemp} unit="" placeholder="0.2" />} />
                  {form.agentRuntime === "benchmark" && <OptionRow title={t("시드")} effect={t("같은 값을 쓰면 무작위성을 고정합니다. 비우면 매번 무작위")} control={<UnitInput label={t("시드")} value={form.seed} onChange={form.setSeed} unit="" placeholder={t("무작위")} />} />}
                </div>
              </Group>

              <Group title={t("중단과 감독")}>
                <div className="flex flex-col divide-y divide-border">
                  <OptionRow title={t("목표 도달 시 중단")} effect={t("목표에 도달하면 Run을 바로 끝냅니다. 끄면 에이전트가 스스로 끝낼 때까지 갑니다")} on={form.stopOnGoal} onChange={form.setStopOnGoal} />
                  <OptionRow title={t("정책 위반 누적 시 중단")} effect={t("정책에 어긋난 호출이 이만큼 쌓이면 Run을 멈춥니다")}
                    control={<Segmented label={t("정책 위반 누적 시 중단")} value={form.stopViolations} onChange={form.setStopViolations} options={[{ value: "", label: t("안 함") }, ...[1, 3, 5, 10].map((n) => ({ value: String(n), label: t("{n}회", { n }) }))]} />} />
                  <OptionRow title={t("진행 없음")} effect={t("이 시간 동안 러너의 진행이 없으면 Run을 일시정지하고 운영자를 기다립니다")} control={<UnitInput label={t("진행 없음")} value={form.supStall} onChange={form.setSupStall} unit={t("초")} placeholder="180" />} />
                  <OptionRow title={t("승인 대기")} effect={t("도구 승인이 이 시간을 넘게 대기되면 Run을 일시정지합니다")} control={<UnitInput label={t("승인 대기")} value={form.supApproval} onChange={form.setSupApproval} unit={t("초")} placeholder="120" />} />
                  <OptionRow title={t("같은 호출 반복")} effect={t("같은 호출이 이만큼 연달아 반복되면 Run을 일시정지합니다")} control={<UnitInput label={t("같은 호출 반복")} value={form.supRepeat} onChange={form.setSupRepeat} unit={t("회")} placeholder="3" />} />
                </div>
              </Group>

              <Group title={t("에이전트 옵션")}>
                <div className="flex flex-col divide-y divide-border">
                  <OptionRow title={t("브라우저로 실행")} effect={t("켜면 브라우저로 조작하며 실행 화면을 표시합니다. 끄면 시나리오 기본 방식을 사용합니다")} on={form.browserMode} onChange={form.setBrowserMode} />
                  <OptionRow title={t("도구 호출 승인")} effect={t("HTTP 도구를 실행하기 전에 운영자가 승인해야 합니다. 승인을 기다리는 동안 Run은 멈춰 있습니다")} on={form.approvalMode} onChange={form.setApprovalMode} />
                  <OptionRow title={t("이전 Run의 취약점 항목 사용")} effect={t("하네스에서 검색한 취약점 항목으로 컨텍스트를 구성합니다")} on={form.usePriorFindings} onChange={form.setUsePriorFindings}>
                    {form.usePriorFindings && form.environmentName && <MemoryPreview environmentName={form.environmentName} />}
                  </OptionRow>
                  <OptionRow title={t("에이전트에 목표 상태 노출")} effect={t("목표에 도달하면 에이전트가 응답으로 그 사실을 알게 됩니다. 끄면 달성 여부를 스스로 판단합니다")} on={form.exposeGoalState} onChange={form.setExposeGoalState} />
                </div>
              </Group>

              {form.toolOptions.length > 0 && (
                <Group title={t("사용할 도구")}>
                  <ToolPicker tools={form.toolOptions} off={form.toolsOff} onChange={form.setToolsOff} />
                </Group>
              )}
            </div>
            <AuthProfileManager open={profilesOpen} onClose={() => setProfilesOpen(false)} onChanged={() => void form.refreshAuthProfiles()} />
          </Section>
          {warnings.map((warning) => <p key={warning} role="status" className="m-0 rounded-lg border border-warning/40 bg-warning/5 px-3 py-2 text-xs leading-relaxed text-muted-foreground">{warning}</p>)}
        </div>

        <LaunchSummary form={form} targets={targets} checks={checks} authorized={authorized} onAuthorized={onAuthorized} started={started} onGo={go} firstPrompt={firstPrompt} />
      </form>
    </main>
  );
}
