import { useState, type ReactNode } from "react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { ChevronDown, ChevronRight } from "@/components/ui/icons";
import { Button } from "../ui/button";
import { Select, Textarea } from "../ui/input";
import { FixButtons, type StepDoc } from "./StepPanel";
import type { Fix, Problem } from "./flowModel";
import { IMPACTS, PHASES, ROLES, impactOf, phaseLabel, roleOf, withTag } from "./techniqueMeta";
import { attackOf } from "./webTaxonomy";

/** A panel section that folds, as the Attack Flow Builder's Properties and Problems do. */
export function Fold({ title, aside, open, onToggle, grow = false, children }: { title: string; aside?: ReactNode; open: boolean; onToggle: () => void; grow?: boolean; children: ReactNode }) {
  const Chevron = open ? ChevronDown : ChevronRight;
  return (
    <section className={cn("flex min-h-0 flex-col border-b border-border last:border-b-0", open && grow && "min-h-0 flex-1")}>
      <button type="button" aria-expanded={open} onClick={onToggle} className="flex h-10 w-full shrink-0 items-center gap-2 border-0 bg-card px-4 text-left text-sm font-medium text-foreground shadow-none outline-none hover:bg-accent/50 focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring">
        <Chevron className="size-4 text-muted-foreground" aria-hidden /><span>{title}</span><span className="ml-auto text-xs font-normal tabular-nums text-muted-foreground">{aside}</span>
      </button>
      {open && <div className={cn("min-h-0 overflow-y-auto", grow && "flex-1")}>{children}</div>}
    </section>
  );
}

const Field = ({ label, children }: { label: string; children: ReactNode }) => (
  <div className="min-w-0"><label className="mb-1.5 block text-xs text-muted-foreground">{label}</label>{children}</div>
);

/** The short form of a step: what a second look needs to fix, with the whole form one double-click away. */
export function StepProperties({ step, number, name, readOnly, onChange, onOpen, onDuplicate, onRemove }: {
  step: StepDoc & { label?: string; code?: string }; number: number; name: string; readOnly: boolean;
  onChange: (patch: Partial<StepDoc>) => void; onOpen: () => void; onDuplicate: () => void; onRemove: () => void;
}) {
  return (
    <fieldset disabled={readOnly} className="m-0 min-w-0 space-y-4 border-0 p-4">
      <div className="min-w-0">
        <p className="m-0 flex items-baseline gap-2 font-mono text-xs text-muted-foreground"><span>{number}</span><span>{step.code ?? (step.technique_id ? attackOf(step.technique_id) : "—")}</span></p>
        <p className="m-0 mt-1 text-sm font-medium leading-snug">{name}</p>
      </div>
      {!readOnly && <div className="grid grid-cols-2 gap-3">
        <Field label={t("전술")}><Select value={step.phase || "Execution"} aria-label={t("전술")} onChange={(event) => onChange({ phase: event.target.value })}>{PHASES.map((phase) => <option key={phase} value={phase}>{phaseLabel(phase)}</option>)}</Select></Field>
        <Field label={t("공격 대상")}><Select value={roleOf(step.tags)} aria-label={t("공격 대상")} onChange={(event) => onChange({ tags: withTag(step.tags, "role:", event.target.value) })}>{ROLES.map((item) => <option key={item.id} value={item.id}>{t(item.label)}</option>)}</Select></Field>
        <Field label={t("영향 수준")}><Select value={impactOf(step.tags)} aria-label={t("영향 수준")} onChange={(event) => onChange({ tags: withTag(step.tags, "impact:", event.target.value) })}>{IMPACTS.map((item) => <option key={item.id} value={item.id}>{t(item.label)}</option>)}</Select></Field>
      </div>}
      <Field label={t("공격 절차")}><Textarea rows={4} value={step.description} maxLength={4000} onChange={(event) => onChange({ description: event.target.value })} /></Field>
      <Field label={t("단계 판정 기준")}><Textarea rows={3} value={step.observation} maxLength={2000} onChange={(event) => onChange({ observation: event.target.value })} /></Field>
      <div className="flex items-center gap-2">
        <Button variant="outline" onClick={onOpen}>{t("자세히 편집")}</Button>
        {!readOnly && <>
          <Button variant="ghost" onClick={onDuplicate}>{t("복제")}</Button>
          <Button variant="ghost" className="text-destructive" onClick={onRemove}>{t("삭제")}</Button>
        </>}
      </div>
    </fieldset>
  );
}

/** What still stops this scenario, errors first; a row selects its step on the graph and brings the ways to mend it. */
export function ProblemList({ problems, names, selectedStepId, onSelect, onFix }: { problems: Problem[]; names: Map<string, string>; selectedStepId: string | null; onSelect: (id: string) => void; onFix: (id: string, fix: Fix) => void }) {
  if (problems.length === 0) return <p className="m-0 px-4 py-5 text-sm text-muted-foreground">{t("실행을 막는 문제가 없습니다")}</p>;
  return (
    <ul className="m-0 list-none p-0" aria-label={t("검증 결과")}>
      {problems.map((problem) => (
        <li key={`${problem.code}-${problem.stepId ?? "flow"}-${problem.message}`} className={cn("border-b border-border last:border-b-0", problem.stepId && problem.stepId === selectedStepId && "bg-accent/60")}>
          <button type="button" disabled={!problem.stepId} onClick={() => problem.stepId && onSelect(problem.stepId)} className="flex w-full items-start gap-3 border-0 bg-transparent px-4 py-2.5 text-left text-sm text-foreground shadow-none outline-none enabled:hover:bg-accent/50 focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring">
            <i className={cn("mt-1.5 size-2 shrink-0 rounded-full", problem.level === "error" ? "bg-destructive-solid" : "bg-muted-foreground/40")} aria-hidden />
            <span className="min-w-0 flex-1">{t(problem.message)}{problem.stepId && names.get(problem.stepId) ? <span className="mt-0.5 block font-mono text-xs text-muted-foreground">{names.get(problem.stepId)}</span> : null}</span>
          </button>
          {problem.fixes && problem.fixes.length > 0 && problem.stepId && <div className="px-4 pb-2.5 text-xs"><FixButtons fixes={problem.fixes} onFix={(fix) => onFix(problem.stepId!, fix)} /></div>}
        </li>
      ))}
    </ul>
  );
}

/** Starts open on properties, and on problems only when asked for: the same two folds the Attack Flow Builder keeps on its right. */
export function useFolds() {
  const [properties, setProperties] = useState(true);
  const [problems, setProblems] = useState(false);
  return { properties, problems, setProperties, setProblems };
}
