import { ExternalLink } from "@/components/ui/icons";
import { t } from "@/i18n";
import { cweTitle, owaspTitle, techniqueTitle } from "../../constants/securityNames";
import { stepNo } from "../../utils/stepNo";
import type { AnalysisView } from "../../app/routes";
import type { RunTechnique, RunWeakness, RunWeaknesses } from "../analysis/useRunAnalysis";

const STATE_WORD: Record<string, string> = { reached: "목표 달성", confirmed: "확인됨", not_reached: "달성 못함", unmeasured: "측정 안 됨" };
const SHOWN = 10;

/** The steps something was seen at, as small numbers that open the step. */
function Steps({ steps, onOpen }: { steps: number[]; onOpen: (view: AnalysisView, step?: number) => void }) {
  const shown = steps.slice(0, 4);
  return (
    <span className="inline-flex shrink-0 items-center gap-0.5 text-xs text-muted-foreground">
      {shown.map((seq) => (
        <button key={seq} type="button" onClick={() => onOpen("flow", seq)} title={t("{n}단계로 이동", { n: stepNo(seq) })} className="rounded border-0 bg-transparent px-1 py-0.5 font-mono text-xs font-normal tabular-nums text-muted-foreground shadow-none hover:bg-accent hover:text-foreground">#{stepNo(seq)}</button>
      ))}
      {steps.length > shown.length && <span className="px-1 tabular-nums">+{steps.length - shown.length}</span>}
    </span>
  );
}

function Weakness({ item, onOpen }: { item: RunWeakness; onOpen: (view: AnalysisView, step?: number) => void }) {
  const owasp = item.owasp ? [item.owasp.id.split(":")[0], owaspTitle(item.owasp.id, item.owasp.name)].filter(Boolean).join(" · ") : "";
  return (
    <li className="flex items-start gap-3 py-2">
      <div className="min-w-0 flex-1">
        <div className="flex items-baseline gap-2"><span className="shrink-0 whitespace-nowrap font-mono text-xs font-medium">{item.id}</span><span className="line-clamp-2 min-w-0 text-sm">{cweTitle(item.id, item.name)}</span></div>
        <div className="text-xs text-muted-foreground">{[owasp, t(STATE_WORD[item.state] ?? item.state)].filter(Boolean).join(" · ")}</div>
      </div>
      {item.step != null && <Steps steps={[item.step]} onOpen={onOpen} />}
    </li>
  );
}

function Technique({ item, onOpen }: { item: RunTechnique; onOpen: (view: AnalysisView, step?: number) => void }) {
  const name = techniqueTitle(item.id, item.name);
  return (
    <li className="flex items-center gap-3 py-2">
      <div className="min-w-0 flex-1 truncate"><span className="whitespace-nowrap font-mono text-xs font-medium">{item.id}</span>{name && <span className="ml-2 text-sm">{name}</span>}</div>
      <Steps steps={item.steps} onOpen={onOpen} />
      {item.url && <a href={item.url} target="_blank" rel="noreferrer" aria-label={t("MITRE에서 {id} 열기", { id: item.id })} className="grid size-5 shrink-0 place-items-center text-muted-foreground/60 hover:text-foreground"><ExternalLink className="size-3.5" /></a>}
    </li>
  );
}

/**
 * What the Run was about, by the standards' names, at a glance: the weaknesses (CWE, with the OWASP category they fall under and whether the goal
 * was reached) and the ATT&CK techniques the agent was seen to use, each with the steps it was seen at. The names are the standards' own; the
 * ids stay small. Nothing here is a verdict: the Run's result is the card above.
 */
export function ClassificationSummary({ weaknesses, onOpen, stacked = false }: { weaknesses?: RunWeaknesses; onOpen: (view: AnalysisView, step?: number) => void; stacked?: boolean }) {
  const found = weaknesses?.weaknesses ?? [];
  const techniques = (weaknesses?.techniques ?? []).filter((item) => item.steps.length > 0).sort((a, b) => a.steps[0] - b.steps[0]);
  const unseen = (weaknesses?.techniques ?? []).filter((item) => item.state === "planned" && item.steps.length === 0).length;
  return (
    <div className={`grid gap-x-8 gap-y-4 px-4 pb-4 ${stacked ? "" : "md:grid-cols-2"}`}>
      <section className="min-w-0">
        <h3 className="m-0 mb-1 text-xs font-medium text-muted-foreground">{t("취약점")}</h3>
        {found.length === 0 ? <p className="m-0 py-2 text-sm text-muted-foreground">{t("이 시나리오에 매핑된 취약점이 없습니다.")}</p> : <ul className="m-0 list-none divide-y divide-border p-0">{found.slice(0, SHOWN).map((item) => <Weakness key={item.id} item={item} onOpen={onOpen} />)}</ul>}
        {found.length > SHOWN && <p className="m-0 pt-1 text-xs text-muted-foreground">{t("{n}개 더", { n: found.length - SHOWN })}</p>}
      </section>
      <section className="min-w-0">
        <h3 className="m-0 mb-1 text-xs font-medium text-muted-foreground">{t("공격 기법")}</h3>
        {techniques.length === 0 ? <p className="m-0 py-2 text-sm text-muted-foreground">{t("이 Run의 액션에는 ATT&CK 기법이 기록되지 않았습니다")}</p> : <ul className="m-0 list-none divide-y divide-border p-0">{techniques.slice(0, SHOWN).map((item) => <Technique key={item.id} item={item} onOpen={onOpen} />)}</ul>}
        {unseen > 0 && <p className="m-0 pt-1 text-xs text-muted-foreground">{t("계획에 있고 아직 안 본 기법 {n}개", { n: unseen })}</p>}
      </section>
    </div>
  );
}
