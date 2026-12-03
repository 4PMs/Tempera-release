import { t } from "@/i18n";
import { VERDICT_SHAPE } from "../run-analysis/AttackTimeline";
import { cn } from "@/lib/utils";
import { runFacts } from "./runFacts";
import { SEVERITY_LABEL, type Derived, type ReportDoc } from "./types";

const seconds = (value: number) => (value < 60 ? `${Math.round(value)} ${t("초")}` : `${Math.round(value / 60)} ${t("분")}`);

/** The figures the document opens with, read from the Run, so the one who writes the summary can see them and not say them again. */
export function RunFacts({ doc, derived }: { doc: ReportDoc; derived: Derived }) {
  const facts = runFacts(derived, doc);
  const cells: [string, React.ReactNode][] = [
    [t("목표"), facts.goal == null ? "—" : facts.goal ? <span className="inline-flex items-center gap-1.5"><i className={cn("block", VERDICT_SHAPE.goal)} aria-hidden />{t("도달")}</span> : t("미도달")],
    [t("소요 시간"), facts.seconds != null ? seconds(facts.seconds) : "—"],
    [t("전체 위험"), facts.worst ? t(SEVERITY_LABEL[facts.worst]) : "—"],
    [t("취약점 항목"), String(facts.findings)],
    [t("차단"), String(facts.blocked)],
    [t("교전 규칙 위반"), String(facts.broken)],
  ];
  return (
    <div className="flex flex-col gap-2 rounded-lg border border-border bg-card p-4">
      <dl className="m-0 grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-3 xl:grid-cols-6">
        {cells.map(([label, value]) => <div key={label} className="flex min-w-0 flex-col gap-0.5"><dt className="text-xs text-muted-foreground">{label}</dt><dd className="m-0 text-base font-medium tabular-nums">{value}</dd></div>)}
      </dl>
      <p className="m-0 text-xs text-muted-foreground">{t("문서 맨 위에 자동으로 들어갑니다. 요약에서는 이 숫자를 되풀이하지 말고 의미를 쓰세요.")}</p>
    </div>
  );
}
