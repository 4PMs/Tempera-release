import { useState, type ReactNode } from "react";
import { t, useLang } from "@/i18n";
import { cn } from "@/lib/utils";
import { ArrowDown, ArrowUp, Tag, Trash2, X } from "@/components/ui/icons";
import { Button } from "../ui/button";
import { Input, Select, Textarea } from "../ui/input";
import { Popover } from "../ui/popover";
import { nextRoles, type Fix, type Problem } from "./flowModel";
import { TechniqueChooser, type Technique } from "./TechniqueChooser";
import { AUTH_STATES, DETECTS, IMPACTS, PHASES, ROLES, detectOf, findingOf, impactOf, phaseLabel, roleLabel, roleOf, systemTags, threatOf, visibleTags, withRole, withTag, type RoleId } from "./techniqueMeta";
import { attackOf, cweName, owaspName, weaknessOf } from "./webTaxonomy";
import { techniqueRisk, useCweVectors } from "./weaknessInfo";
import { BAND_LABEL, BAND_TEXT } from "./cvss";
import { ACTION_LABEL, type Decision } from "./roeCheck";
import { builderText } from "./catalogCopy";

export type StepDoc = { auth_state?: string; tool?: string; target?: string; payload?: string; cleanup?: string; id: string; name: string; from_asset_id: string; to_asset_id: string; technique_id: string; variant_id: string; phase: string; tags: string[]; description: string; observation: string; requirements: string };
type Tab = "define" | "run" | "defense";

const DECISION_TEXT: Record<Decision, string> = { allow: "허용", require_approval: "사전 승인 필요", deny: "금지" };
const decisionTone = (decision: Decision) => (decision === "deny" ? "text-destructive" : decision === "require_approval" ? "text-warning" : "text-muted-foreground");

/** The ways to mend a problem, one press each. */
export function FixButtons({ fixes, onFix }: { fixes: Fix[]; onFix: (fix: Fix) => void }) {
  return (
    <span className="mt-1.5 flex flex-wrap items-center gap-1.5 pl-4">
      <span className="text-muted-foreground">{t("추천")}</span>
      {fixes.map((fix) => (
        <button key={fix.kind === "role" ? fix.role : `move-${fix.to}`} type="button" onClick={() => onFix(fix)} className="inline-flex h-6 items-center rounded-md border border-border bg-transparent px-2 text-xs text-foreground shadow-none outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring">
          {fix.kind === "role" ? `${t("공격 대상")} ${t(roleLabel(fix.role))}` : t("{n}번째로 이동", { n: fix.to + 1 })}
        </button>
      ))}
    </span>
  );
}

const Field = ({ label, htmlFor, children }: { label: string; htmlFor?: string; children: ReactNode }) => (
  <div className="min-w-0"><label htmlFor={htmlFor} className="mb-1.5 block text-xs text-muted-foreground">{label}</label>{children}</div>
);
/** One line of reference: what it is, then its value. */
const Row = ({ label, children }: { label: string; children: ReactNode }) => (
  <div className="flex items-baseline gap-3 py-2 text-sm"><dt className="w-16 shrink-0 text-xs text-muted-foreground">{label}</dt><dd className="m-0 min-w-0 flex-1">{children}</dd></div>
);

/**
 * The selected step, opened beside the flow. Three tabs keep it short enough to read without scrolling: what the step is (technique, tactic, target),
 * how it is run (procedure and verdict), and what surrounds it for the defence (impact, expected detection, the RoE verdict, the weakness it exercises).
 */
export function StepPanel({ step, number, previousRole, first, last, techniques, problems, readOnly = false, columns = false, roeVerdict, onFix, onChange, onMove, onDuplicate, onRemove, onClose }: {
  step: StepDoc & { label?: string; code?: string }; number: number; previousRole?: RoleId; first: boolean; last: boolean; techniques: Technique[]; problems: Problem[]; readOnly?: boolean; columns?: boolean; onFix?: (fix: Fix) => void; roeVerdict?: { decision: Decision; actions: Array<{ action: string; decision: Decision }> };
  onChange: (patch: Partial<StepDoc>) => void; onMove: (direction: -1 | 1) => void; onDuplicate: () => void; onRemove: () => void; onClose: () => void;
}) {
  useLang();
  const [tab, setTab] = useState<Tab>("define");
  const [choosing, setChoosing] = useState(false);
  const technique = techniques.find((item) => item.id === step.technique_id);
  const role = roleOf(step.tags);
  const weakness = weaknessOf(step.technique_id);
  const risk = techniqueRisk(step.technique_id, useCweVectors());
  const title = step.label ?? builderText(technique?.label ?? (step.technique_id || t("공격 기법을 고르세요")));
  const runIncomplete = !step.description.trim() || !step.observation.trim();
  const tabs: Array<{ id: Tab; label: string; dot?: boolean }> = [{ id: "define", label: t("정의"), dot: !step.technique_id }, { id: "run", label: t("실행"), dot: runIncomplete }, { id: "defense", label: t("방어"), dot: roeVerdict?.decision === "deny" }];
  return (
    <aside className="flex h-full min-h-0 w-full flex-col bg-card" aria-label={t("선택한 공격 단계")}>
      <header className="border-b border-border px-4 pb-3 pt-3">
        <div className="flex items-center gap-2">
          <span className="rounded-md bg-muted px-1.5 py-0.5 font-mono text-xs text-foreground">{step.code ?? (step.technique_id ? attackOf(step.technique_id) : "—")}</span>
          <span className="text-xs text-muted-foreground">{t("공격 단계")} {number}</span>
          <div className="ml-auto flex items-center">
            {!readOnly && <>
              <Button variant="ghost" size="icon" aria-label={t("앞으로")} title="Alt+↑" disabled={first} onClick={() => onMove(-1)}><ArrowUp className="size-4" /></Button>
              <Button variant="ghost" size="icon" aria-label={t("뒤로")} title="Alt+↓" disabled={last} onClick={() => onMove(1)}><ArrowDown className="size-4" /></Button>
              <Popover align="end" className="w-56 p-1" trigger={({ toggle }) => <Button variant="ghost" size="icon" aria-label={t("더 보기")} onClick={toggle}>⋯</Button>}>
                {(close) => (
                  <div role="menu" className="text-sm">
                    <button type="button" role="menuitem" onClick={() => { close(); onDuplicate(); }} className="flex w-full items-center justify-between border-0 bg-transparent px-3 py-2 text-left text-sm text-foreground shadow-none outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring">{t("공격 단계 복제")}<kbd className="font-mono text-xs text-muted-foreground">Ctrl+D</kbd></button>
                    <button type="button" role="menuitem" onClick={() => { close(); onRemove(); }} className="flex w-full items-center justify-between border-0 bg-transparent px-3 py-2 text-left text-sm text-destructive shadow-none outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring"><span className="inline-flex items-center gap-2"><Trash2 className="size-4" />{t("공격 단계 삭제")}</span><kbd className="font-mono text-xs text-muted-foreground">Del</kbd></button>
                  </div>
                )}
              </Popover>
            </>}
            {!columns && <Button variant="ghost" size="icon" aria-label={t("닫기")} title="Esc" onClick={onClose}><X className="size-4" /></Button>}
          </div>
        </div>
        <h2 className="m-0 mt-2 truncate text-base font-semibold" title={title}>{title}</h2>
        <p className="m-0 mt-0.5 truncate text-sm text-muted-foreground">{phaseLabel(step.phase || "Execution")} · {t(roleLabel(role))}</p>
        {risk && <p className="m-0 mt-1 flex flex-wrap items-baseline gap-x-3 text-xs text-muted-foreground"><span><span className="font-mono">{risk.cwe}</span></span><span title={owaspName(risk.owasp)}><span className="font-mono">{risk.owasp.slice(0, 3)}</span> {owaspName(risk.owasp)}</span>{risk.score !== null && risk.band && <span>CVSS <span className={cn("font-mono tabular-nums", BAND_TEXT[risk.band])}>{risk.score.toFixed(1)}</span> {t(BAND_LABEL[risk.band])}</span>}</p>}
        {problems.length > 0 && (
          <ul className="m-0 mt-3 list-none space-y-1 rounded-lg bg-muted/50 p-2.5" aria-label={t("이 공격 단계의 문제")}>
            {problems.map((problem) => (
              <li key={`${problem.code}-${problem.message}`} className="text-xs leading-snug">
                <span className="flex items-start gap-2"><i className={cn("mt-1 size-2 shrink-0 rounded-full", problem.level === "error" ? "bg-destructive-solid" : "bg-muted-foreground")} aria-hidden /><span>{t(problem.message)}</span></span>
                {problem.fixes && problem.fixes.length > 0 && onFix && !readOnly && <FixButtons fixes={problem.fixes} onFix={onFix} />}
              </li>
            ))}
          </ul>
        )}
      </header>

      {!columns && <div role="tablist" aria-label={t("공격 단계 정보")} className="flex gap-5 border-b border-border px-4">
        {tabs.map((item) => (
          <button key={item.id} type="button" role="tab" aria-selected={tab === item.id} onClick={() => setTab(item.id)} className={cn("-mb-px flex h-10 items-center gap-1.5 border-0 border-b-2 bg-transparent px-0 text-sm shadow-none outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring", tab === item.id ? "border-primary font-medium text-foreground" : "border-transparent text-muted-foreground hover:text-foreground")}>
            {item.label}{item.dot && <i className="size-1.5 rounded-full bg-muted-foreground" aria-hidden />}
          </button>
        ))}
      </div>}

      <fieldset disabled={readOnly} className={cn("m-0 min-h-0 min-w-0 flex-1 overflow-y-auto border-0 p-4", columns ? "grid grid-cols-3 content-start gap-x-8" : "pb-16")}>
        {(columns || tab === "define") && (
          <div className="space-y-4">{columns && <h3 className="m-0 text-xs font-normal text-muted-foreground">{t("정의")}</h3>}
            <div className="relative">
              <Field label={t("공격 기법")}>
                <button type="button" onClick={() => setChoosing((value) => !value)} className="flex h-[30px] w-full items-center gap-2 rounded-lg border border-border bg-card px-3 text-left text-sm shadow-none outline-none hover:border-primary focus-visible:ring-2 focus-visible:ring-ring" aria-expanded={choosing}>
                  <Tag className="size-3.5 shrink-0 text-muted-foreground" aria-hidden /><span className="truncate">{builderText(technique?.label ?? (step.technique_id || t("고르기")))}</span>
                </button>
              </Field>
              {choosing && <div className="relative z-40"><TechniqueChooser techniques={techniques} selected={step.technique_id} onChoose={(id) => onChange({ technique_id: id, variant_id: "" })} onClose={() => setChoosing(false)} /></div>}
            </div>
            <div className="grid grid-cols-2 gap-3">
              <Field label={t("전술")} htmlFor="step-phase"><Select id="step-phase" value={step.phase || "Execution"} onChange={(event) => onChange({ phase: event.target.value })}>{PHASES.map((phase) => <option key={phase} value={phase}>{phaseLabel(phase)}</option>)}</Select></Field>
              <Field label={t("공격 대상")} htmlFor="step-role">
                <Select id="step-role" value={role} onChange={(event) => onChange({ tags: withRole(step.tags, event.target.value as RoleId) })}>
                  {ROLES.map((item) => { const move = nextRoles(previousRole).find((option) => option.role === item.id); return <option key={item.id} value={item.id}>{t(roleLabel(item.id))}{move?.reason ? ` (${t(move.reason)})` : ""}</option>; })}
                </Select>
              </Field>
            </div>
            {technique && technique.variants.length > 0 && <Field label={t("변형 (선택)")} htmlFor="step-variant"><Select id="step-variant" value={step.variant_id} onChange={(event) => onChange({ variant_id: event.target.value })}><option value="">{t("지정 안 함")}</option>{technique.variants.map((variant) => <option key={variant.id} value={variant.id}>{builderText(variant.label)}</option>)}</Select></Field>}
            <Field label={t("공격 단계 이름")} htmlFor="step-name"><Input id="step-name" value={step.name} maxLength={200} onChange={(event) => onChange({ name: event.target.value })} /></Field>
            <Field label={t("선행 인증 상태")} htmlFor="step-auth"><Select id="step-auth" value={step.auth_state ?? ""} onChange={(event) => onChange({ auth_state: event.target.value })}>{AUTH_STATES.map((item) => <option key={item.id} value={item.id}>{t(item.label)}</option>)}</Select></Field>
            <Field label={t("대상 경로·파라미터")} htmlFor="step-target"><Input id="step-target" className="font-mono" value={step.target ?? ""} maxLength={500} placeholder="/api/orders/{id}" onChange={(event) => onChange({ target: event.target.value })} /></Field>
          </div>
        )}

        {(columns || tab === "run") && (
          <div className="space-y-4">{columns && <h3 className="m-0 text-xs font-normal text-muted-foreground">{t("실행")}</h3>}
            <Field label={t("도구")} htmlFor="step-tool"><Input id="step-tool" value={step.tool ?? ""} maxLength={200} placeholder="Burp Suite, sqlmap, curl" onChange={(event) => onChange({ tool: event.target.value })} /></Field>
            <Field label={t("명령·페이로드")} htmlFor="step-payload"><Textarea id="step-payload" className="font-mono text-xs" rows={columns ? 5 : 4} value={step.payload ?? ""} maxLength={4000} onChange={(event) => onChange({ payload: event.target.value })} /></Field>
            <Field label={t("공격 절차")} htmlFor="step-description"><Textarea id="step-description" rows={columns ? 6 : 6} value={step.description} maxLength={4000} onChange={(event) => onChange({ description: event.target.value })} /></Field>
            <Field label={t("단계 판정 기준")} htmlFor="step-observation"><Textarea id="step-observation" rows={4} value={step.observation} maxLength={2000} onChange={(event) => onChange({ observation: event.target.value })} /></Field>
            <Field label={t("필요한 테스트 정보")} htmlFor="step-requirements"><Textarea id="step-requirements" rows={3} value={step.requirements} maxLength={2000} onChange={(event) => onChange({ requirements: event.target.value })} /></Field>
          </div>
        )}

        {(columns || tab === "defense") && (
          <div className="space-y-5">{columns && <h3 className="m-0 text-xs font-normal text-muted-foreground">{t("방어")}</h3>}
            <div className="grid grid-cols-2 gap-3">
              <Field label={t("영향 수준")} htmlFor="step-impact"><Select id="step-impact" value={impactOf(step.tags)} onChange={(event) => onChange({ tags: withTag(step.tags, "impact:", event.target.value) })}>{IMPACTS.map((item) => <option key={item.id} value={item.id}>{t(item.label)}</option>)}</Select></Field>
              <Field label={t("기대 탐지")} htmlFor="step-detect"><Select id="step-detect" value={detectOf(step.tags)} onChange={(event) => onChange({ tags: withTag(step.tags, "detect:", event.target.value) })}>{DETECTS.map((item) => <option key={item.id} value={item.id}>{t(item.label)}</option>)}</Select></Field>
            </div>
            {roeVerdict && (
              <section aria-label="RoE">
                <h3 className="m-0 mb-1 flex items-baseline justify-between text-xs font-normal text-muted-foreground"><span>RoE</span><span className={cn("text-sm", decisionTone(roeVerdict.decision))}>{t(DECISION_TEXT[roeVerdict.decision])}</span></h3>
                <ul className="m-0 list-none divide-y divide-border rounded-lg border border-border p-0">
                  {roeVerdict.actions.map((item) => <li key={item.action} className="flex items-center justify-between gap-3 px-3 py-2 text-sm"><span>{t(ACTION_LABEL[item.action] ?? item.action)}</span><span className={cn("text-xs", decisionTone(item.decision))}>{t(DECISION_TEXT[item.decision])}</span></li>)}
                </ul>
              </section>
            )}
            {(step.technique_id || findingOf(step.tags) || threatOf(step.tags)) && (
              <section aria-label={t("근거")}>
                <h3 className="m-0 text-xs font-normal text-muted-foreground">{t("근거")}</h3>
                <dl className="m-0 divide-y divide-border">
                  {step.technique_id && <Row label="ATT&CK"><span className="font-mono text-xs">{attackOf(step.technique_id)}</span></Row>}
                  {weakness && <Row label="CWE"><span className="font-mono text-xs">{weakness.cwe}</span> <span className="text-muted-foreground">{cweName(weakness.cwe)}</span></Row>}
                  {risk?.score != null && risk.band && <Row label="CVSS"><span className={cn("font-mono text-xs tabular-nums", BAND_TEXT[risk.band])}>{risk.score.toFixed(1)}</span> <span className="text-muted-foreground">{t(BAND_LABEL[risk.band])}</span></Row>}
                  {weakness && <Row label="OWASP"><span className="font-mono text-xs">{weakness.owasp.slice(0, 3)}</span> <span className="text-muted-foreground">{owaspName(weakness.owasp)}</span></Row>}
                  {findingOf(step.tags) && <Row label={t("근거 취약점 항목")}><span className="font-mono text-xs">{findingOf(step.tags)}</span></Row>}
                  {threatOf(step.tags) && <Row label={t("근거 위협")}><span className="font-mono text-xs">{threatOf(step.tags)}</span></Row>}
                </dl>
              </section>
            )}
            <Field label={t("정리 방법")} htmlFor="step-cleanup"><Textarea id="step-cleanup" rows={3} value={step.cleanup ?? ""} maxLength={2000} placeholder={t("변경한 데이터, 만든 계정, 올린 파일을 되돌리는 방법")} onChange={(event) => onChange({ cleanup: event.target.value })} /></Field>
            <Field label={t("태그 (선택)")} htmlFor="step-tags"><Input id="step-tags" value={visibleTags(step.tags).join(", ")} onChange={(event) => onChange({ tags: [...event.target.value.split(",").map((tag) => tag.trim()).filter(Boolean).slice(0, 17), ...systemTags(step.tags)] })} /></Field>
          </div>
        )}
      </fieldset>
    </aside>
  );
}
