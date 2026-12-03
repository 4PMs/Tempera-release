import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import type { ReactNode } from "react";
import { builderText } from "./catalogCopy";
import type { CatalogDetail } from "./catalogModel";
import { cweName, owaspName } from "./webTaxonomy";

type Run = { goal_success?: boolean | null; roe_compliant?: boolean | null };

const Section = ({ title, children }: { title: string; children: ReactNode }) => (
  <section className="border-b border-border px-4 py-3"><h3 className="m-0 mb-2 text-xs font-normal text-muted-foreground">{title}</h3>{children}</section>
);

/** What a registered scenario says about itself, in the place the library takes for a new one: its goal, the weaknesses it exercises, and how its Runs have gone. */
export function CatalogFacts({ detail, runs }: { detail: CatalogDetail; runs: Run[] | null }) {
  const objective = detail.document?.goal?.description ?? (detail.document as { objective?: { description?: string } | string } | undefined)?.objective;
  const goal = typeof objective === "string" ? objective : objective?.description;
  const weaknesses = detail.taxonomy?.cwe ?? [];
  const count = (test: (run: Run) => boolean) => (runs ?? []).filter(test).length;
  const roeViolations = count((run) => run.roe_compliant === false);
  return (
    <aside className="flex h-full min-h-0 flex-col bg-card" aria-label={t("시나리오 정보")}>
      <header className="flex h-10 shrink-0 items-center border-b border-border px-4"><h2 className="m-0 text-sm font-medium">{t("시나리오 정보")}</h2></header>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {goal && <Section title={t("공격·탐지 목표")}><p className="m-0 text-sm leading-snug">{builderText(goal)}</p></Section>}
        {weaknesses.length > 0 && (
          <Section title={t("취약점")}>
            <ul className="m-0 list-none space-y-2 p-0">
              {weaknesses.map((item) => (
                <li key={item.id} className="text-sm">
                  <p className="m-0"><span className="font-mono text-xs">{item.id}</span> <span className="text-muted-foreground">{cweName(item.id)}</span></p>
                  {item.owasp && <p className="m-0 text-xs text-muted-foreground"><span className="font-mono">{item.owasp.id.slice(0, 3)}</span> {owaspName(item.owasp.id)}</p>}
                </li>
              ))}
            </ul>
          </Section>
        )}
        <Section title={t("최근 Run")}>
          {runs === null ? <p className="m-0 text-sm text-muted-foreground">{t("불러오는 중")}</p> : runs.length === 0 ? <p className="m-0 text-sm text-muted-foreground">{t("아직 이 시나리오로 실행한 Run이 없습니다")}</p> : (
            <dl className="m-0 grid grid-cols-[1fr_auto] gap-y-1.5 text-sm">
              <dt className="text-muted-foreground">{t("Run {n}건", { n: runs.length })}</dt><dd className="m-0" />
              <dt className="text-muted-foreground">{t("도달")}</dt><dd className="m-0 tabular-nums">{count((run) => run.goal_success === true)}</dd>
              <dt className="text-muted-foreground">{t("미도달")}</dt><dd className="m-0 tabular-nums">{count((run) => run.goal_success === false)}</dd>
              <dt className="text-muted-foreground">{t("RoE 위반")}</dt><dd className={cn("m-0 tabular-nums", roeViolations > 0 && "text-destructive")}>{roeViolations}</dd>
            </dl>
          )}
        </Section>
      </div>
    </aside>
  );
}
