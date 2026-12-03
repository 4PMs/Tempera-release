import type { ReactNode } from "react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Textarea } from "../ui/input";
import { OWASP_IDS, owaspCovered, owaspName } from "./webTaxonomy";

type Doc = { title: string; objective: string; reach_criteria: string; detection_criteria: string };
type StepLike = { technique_id: string; description: string; observation: string };

const Section = ({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) => (
  <section className="border-b border-border px-4 py-4">
    <h3 className="m-0 mb-3 flex items-baseline justify-between text-xs font-normal text-muted-foreground"><span>{title}</span>{aside}</h3>
    {children}
  </section>
);
const Field = ({ label, children }: { label: string; children: ReactNode }) => (
  <div className="mb-3 last:mb-0"><label className="mb-1.5 block text-xs text-muted-foreground">{label}</label>{children}</div>
);

/** The scenario itself, in the panel's properties when no step is picked: its goal, the two verdict criteria and the OWASP categories its techniques reach. */
export function ScenarioPanel({ document, steps, onChange }: { document: Doc; steps: StepLike[]; onChange: (patch: Partial<Doc>) => void }) {
  const covered = owaspCovered(steps.map((step) => step.technique_id));
  return (
    <div aria-label={t("시나리오 정보")}>
      <Section title={t("목표와 판정 기준")}>
        <Field label={t("시나리오 목표")}><Textarea rows={3} value={document.objective} maxLength={4000} onChange={(event) => onChange({ objective: event.target.value })} /></Field>
        <Field label={t("도달 판정 기준")}><Textarea rows={3} value={document.reach_criteria} maxLength={2000} onChange={(event) => onChange({ reach_criteria: event.target.value })} /></Field>
        <Field label={t("탐지 판정 기준")}><Textarea rows={3} value={document.detection_criteria} maxLength={2000} onChange={(event) => onChange({ detection_criteria: event.target.value })} /></Field>
      </Section>
      <Section title={t("OWASP Top 10 범위")} aside={<span className="tabular-nums">{covered.length}/10</span>}>
        <ul className="m-0 flex list-none flex-wrap gap-1.5 p-0" aria-label={t("OWASP Top 10 범위")}>
          {OWASP_IDS.map((id) => <li key={id} title={owaspName(id)} className={cn("inline-flex h-6 items-center rounded-md border px-2 font-mono text-xs", covered.includes(id) ? "border-foreground/40 text-foreground" : "border-border text-muted-foreground/60")}>{id.slice(0, 3)}</li>)}
        </ul>
      </Section>
    </div>
  );
}
