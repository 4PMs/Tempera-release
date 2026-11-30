import { msg, t } from "@/i18n";
import { useEffect, useState, type ReactNode } from "react";
import { ExternalLink } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/ui/sheet";
import { api } from "../../api/client";
import type { ControlCoverage, ControlDetail, Framework, ScenarioOutcome } from "./coverage";

const SEVERITY_TONE: Record<string, string> = {
  상: "bg-destructive/10 text-destructive",
  중: "bg-warning/10 text-warning",
  하: "bg-secondary text-muted-foreground",
};

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-1.5">
      <h3 className="m-0 text-xs font-medium text-muted-foreground">{title}</h3>
      {children}
    </section>
  );
}

const Text = ({ value }: { value?: string | null }) => (value ? <p className="m-0 whitespace-pre-wrap text-sm leading-relaxed">{value}</p> : <p className="m-0 text-sm text-muted-foreground">—</p>);

/** What a control asks for, how it is checked, and which scenarios currently exercise it. */
export function ControlDetailSheet({ row, framework, outcomes, onClose, onOpenScenario }: {
  row: ControlCoverage;
  framework?: Framework;
  outcomes: Map<string, ScenarioOutcome>;
  onClose: () => void;
  onOpenScenario: (scenarioId: string) => void;
}) {
  const [detail, setDetail] = useState<ControlDetail>();
  const [failed, setFailed] = useState(false);
  const { control } = row;

  useEffect(() => {
    let cancelled = false;
    setDetail(undefined);
    setFailed(false);
    api.getControl(control.id).then((value: ControlDetail) => { if (!cancelled) setDetail(value); }).catch(() => { if (!cancelled) setFailed(true); });
    return () => { cancelled = true; };
  }, [control.id]);

  return (
    <Sheet open onClose={onClose} title={control.title} description={control.id} className="max-w-2xl">
      <div className="flex flex-col gap-5">
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          {framework && <span className="rounded-full bg-primary/10 px-2 py-0.5 font-medium text-primary">{framework.label}</span>}
          {control.category && <span className="rounded-full bg-secondary px-2 py-0.5">{control.category}</span>}
          {control.scope && <span className="rounded-full bg-secondary px-2 py-0.5 text-muted-foreground">{control.scope}</span>}
          {control.severity && <span className={cn("rounded-full px-2 py-0.5", SEVERITY_TONE[control.severity] ?? "bg-secondary")}>{t("중요도")} {t(control.severity)}</span>}
        </div>

        {framework?.note && <p className="m-0 rounded-md border border-border bg-secondary/40 px-3 py-2 text-xs text-muted-foreground">{framework.note}</p>}

        {failed && <p role="alert" className="m-0 rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive">{t("검증 항목 상세를 불러오지 못했습니다.")}</p>}
        <Section title={t("진단 방법")}>{detail || failed ? <Text value={detail?.method} /> : <span className="h-4 w-2/3 animate-pulse rounded bg-secondary" />}</Section>
        <Section title={t("적합 기준")}>{detail || failed ? <Text value={detail?.criterion} /> : <span className="h-4 w-1/2 animate-pulse rounded bg-secondary" />}</Section>

        {detail && (detail.porosity || detail.osstmm_control || detail.osstmm_limitation) && (
          <Section title={t("OSSTMM 분류")}>
            <dl className="m-0 grid grid-cols-3 gap-3 text-sm">
              {([["Porosity", detail.porosity], [t("OSSTMM 통제"), detail.osstmm_control], [t("한계"), detail.osstmm_limitation]] as const).map(([name, value]) => (
                <div key={name}><dt className="text-xs text-muted-foreground">{name}</dt><dd className="m-0 font-medium">{value ?? "—"}</dd></div>
              ))}
            </dl>
          </Section>
        )}

        <Section title={t("연결된 시나리오 {n}개", { n: row.scenarios.length })}>
          {row.scenarios.length === 0 ? (
            <p className="m-0 text-sm text-muted-foreground">{t("이 검증 항목을 시험하는 시나리오가 아직 없습니다. 시나리오 화면에서 방패 버튼으로 연결할 수 있습니다.")}</p>
          ) : (
            <ul className="m-0 flex list-none flex-col divide-y divide-border rounded-lg border border-border p-0">
              {row.scenarios.map((scenario) => {
                const result = outcomes.get(scenario);
                return (
                  <li key={scenario} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2">
                    <button type="button" onClick={() => onOpenScenario(scenario)} className="border-0 bg-transparent p-0 font-mono text-xs font-medium shadow-none hover:underline">{scenario}</button>
                    <span className="ml-auto text-xs tabular-nums text-muted-foreground">
                      {result ? (
                        <>{t("도달")} {result.goalSuccess}/{result.evaluated} · <span className={result.violated > 0 ? "text-destructive" : undefined}>{t("RoE 위반")} {result.violated}/{result.evaluated}</span></>
                      ) : t("완료된 Run 없음")}
                    </span>
                  </li>
                );
              })}
            </ul>
          )}
          <p className="m-0 text-xs text-muted-foreground">{t("연결은 “무엇을 시험하는가”의 표시이고, 수치는 원시 Run 결과입니다. 이 검증 항목의 적합 여부 판정이 아닙니다.")}</p>
        </Section>

        {control.source_url && (
          <Button variant="outline" size="sm" className="self-start" onClick={() => window.open(control.source_url!, "_blank", "noopener,noreferrer")}>
            <ExternalLink />{t("출처 열기")}
          </Button>
        )}
      </div>
    </Sheet>
  );
}
