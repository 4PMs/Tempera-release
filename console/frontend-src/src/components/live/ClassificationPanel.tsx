import { PanelEmpty } from "./PanelEmpty";
import { useCallback, useEffect, useRef, useState } from "react";
import { ChevronRight, ExternalLink } from "@/components/ui/icons";
import { api } from "@/api/client";
import { t, useLang } from "@/i18n";
import { cn } from "@/lib/utils";
import { cweTitle, owaspTitle, techniqueTitle } from "@/constants/securityNames";
import type { RunTechnique, RunWeaknesses } from "../analysis/useRunAnalysis";
import { useOnPulse } from "./runPulse";

const POLL_MS = 15_000;

/** The Run's weakness and technique mapping, read again while it goes (steps get tagged as the agent works). */
function useRunWeaknesses(runId: string, live: boolean): RunWeaknesses | undefined {
  const [data, setData] = useState<RunWeaknesses>();
  const current = useRef(runId);
  useEffect(() => { current.current = runId; setData(undefined); }, [runId]);
  const load = useCallback(() => {
    const id = runId;
    void api.getRunWeaknesses(id).then((next: RunWeaknesses) => { if (current.current === id) setData(next); }).catch(() => undefined);
  }, [runId]);
  useOnPulse(runId, live, POLL_MS, load);
  return data;
}

const WEAKNESS_STATE: Record<string, string> = { reached: "도달", confirmed: "확인됨", not_reached: "미도달", unmeasured: "측정 안 됨" };

/** The feed card of a step, found by the number the step carries (see StepFeed). */
const showStep = (seq: number) => document.getElementById(`run-step-${seq}`)?.scrollIntoView({ behavior: "smooth", block: "center" });

/** The steps something was seen at, as small numbers that take the feed to the step. */
function StepNumbers({ steps }: { steps: number[] }) {
  const shown = steps.slice(0, 5);
  return (
    <span className="inline-flex shrink-0 items-center gap-0.5 text-xs text-muted-foreground">
      {shown.map((seq) => (
        <button key={seq} type="button" onClick={() => showStep(seq)} title={t("{n}단계로 이동", { n: seq + 1 })} className="rounded border-0 bg-transparent px-1 py-0.5 font-mono text-xs font-normal tabular-nums text-muted-foreground shadow-none hover:bg-accent hover:text-foreground">{seq + 1}</button>
      ))}
      {steps.length > shown.length && <span className="px-1 tabular-nums">+{steps.length - shown.length}</span>}
    </span>
  );
}

function Heading({ title, note }: { title: string; note?: string }) {
  return (
    <div className="flex items-baseline gap-2 px-4 pb-1 pt-5">
      <h3 className="m-0 text-xs font-medium text-muted-foreground">{title}</h3>
      {note && <span className="text-xs text-muted-foreground/70">{note}</span>}
    </div>
  );
}

/** A technique: its name (or its id when it has none) and, quietly, the id and where it was seen. */
function TechniqueRow({ item }: { item: RunTechnique }) {
  const name = techniqueTitle(item.id, item.name);
  return (
    <li className="flex items-center gap-3 px-4 py-2">
      <div className="min-w-0 flex-1">
        <div className="truncate text-sm" title={name ?? item.id}>{name ?? <span className="font-mono">{item.id}</span>}</div>
        {name && <div className="font-mono text-2xs text-muted-foreground">{item.id}{item.tactic_id ? ` · ${item.tactic_id}` : ""}</div>}
      </div>
      {item.steps.length > 0 && <StepNumbers steps={item.steps} />}
      {item.url && <a href={item.url} target="_blank" rel="noreferrer" aria-label={t("MITRE에서 {id} 열기", { id: item.id })} className="grid size-5 shrink-0 place-items-center text-muted-foreground/60 hover:text-foreground"><ExternalLink className="size-3.5" /></a>}
    </li>
  );
}

/**
 * What the Run is about, by the standards' names, and how far it got. The weaknesses (CWE) come first with the OWASP category they fall under and
 * whether the goal was reached. The ATT&CK techniques are told apart by what happened: the ones the agent was seen to use (with the steps, which take
 * the feed to them), the planned ones not yet seen, and the ones outside the plan, folded away since they are the longest and least asked for.
 */
export function ClassificationPanel({ runId, live, waiting = live }: { runId: string; live: boolean; waiting?: boolean }) {
  useLang();
  const data = useRunWeaknesses(runId, live);
  const [outsideOpen, setOutsideOpen] = useState(false);
  if (!data) return <PanelEmpty>{t("불러오는 중…")}</PanelEmpty>;
  const weaknesses = data.weaknesses ?? [];
  const techniques = data.techniques ?? [];
  if (weaknesses.length === 0 && techniques.length === 0) return <PanelEmpty>{waiting ? t("아직 기록된 분류가 없습니다") : t("기록된 분류가 없습니다")}</PanelEmpty>;
  const planned = techniques.filter((item) => item.state === "planned");
  const seen = techniques.filter((item) => item.steps.length > 0 && item.state !== "extra").sort((a, b) => a.steps[0] - b.steps[0]);
  const notSeen = planned.filter((item) => item.steps.length === 0);
  const outside = techniques.filter((item) => item.state === "extra").sort((a, b) => (a.steps[0] ?? 0) - (b.steps[0] ?? 0));
  return (
    <div className="flex flex-col pb-4">
      {weaknesses.length > 0 && (
        <>
          <Heading title={t("취약점")} />
          <ul className="m-0 list-none p-0">
            {weaknesses.map((item) => {
              const name = cweTitle(item.id, item.name);
              const owasp = item.owasp ? owaspTitle(item.owasp.id, item.owasp.name) : null;
              return (
              <li key={item.id} className="flex flex-col gap-1 px-4 py-2.5">
                <div className="flex items-baseline gap-2">
                  <span className="text-sm font-medium">{item.id}</span>
                  {item.owasp && <span className="min-w-0 truncate text-xs text-muted-foreground" title={owasp ?? item.owasp.id}>{item.owasp.id.split(":")[0]}{owasp ? ` · ${owasp}` : ""}</span>}
                  <span className={cn("ml-auto shrink-0 text-xs", item.state === "not_reached" || item.state === "unmeasured" ? "text-muted-foreground" : "font-medium text-foreground")}>{t(WEAKNESS_STATE[item.state] ?? item.state)}</span>
                  {item.step != null && <StepNumbers steps={[item.step]} />}
                  {item.url && <a href={item.url} target="_blank" rel="noreferrer" aria-label={t("MITRE에서 {id} 열기", { id: item.id })} className="grid size-5 shrink-0 place-items-center text-muted-foreground/60 hover:text-foreground"><ExternalLink className="size-3.5" /></a>}
                </div>
                {name && <p className="m-0 line-clamp-2 text-xs leading-relaxed text-muted-foreground" title={name}>{name}</p>}
              </li>
              );
            })}
          </ul>
        </>
      )}
      {seen.length > 0 && (
        <>
          <Heading title={t("관측된 ATT&CK 기법")} note={String(seen.length)} />
          <ul className="m-0 list-none p-0">{seen.map((item) => <TechniqueRow key={item.id} item={item} />)}</ul>
        </>
      )}
      {notSeen.length > 0 && (
        <>
          <Heading title={t("계획된 ATT&CK 기법(미관측)")} note={String(notSeen.length)} />
          <ul className="m-0 list-none p-0">{notSeen.map((item) => <TechniqueRow key={item.id} item={item} />)}</ul>
        </>
      )}
      {outside.length > 0 && (
        <>
          <button type="button" aria-expanded={outsideOpen} onClick={() => setOutsideOpen(!outsideOpen)} className="mt-3 flex items-center gap-1.5 rounded-none border-0 bg-transparent px-4 py-2 text-left text-xs font-normal text-muted-foreground shadow-none hover:text-foreground">
            <ChevronRight className={cn("size-3.5 transition-transform", outsideOpen && "rotate-90")} aria-hidden />{t("계획 외 ATT&CK 기법 {n}개", { n: outside.length })}
          </button>
          {outsideOpen && <ul className="m-0 list-none p-0">{outside.map((item) => <TechniqueRow key={item.id} item={item} />)}</ul>}
        </>
      )}
    </div>
  );
}
