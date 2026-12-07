import { t } from "@/i18n";
import { Panel } from "@/components/ui/panel";
import { aggregateVerification, VERIFICATION_NOTE } from "../findings/findingVerification";
import type { Finding } from "./findingsFeed";

/**
 * What independent verification says about this environment's findings, as one trust figure instead of a Run list: Run
 * history already lives in Run 분석, so this panel earns its place by showing what a Run list can't — how much of what the
 * console reports has been checked against evidence someone else reproduced.
 */
export function VerificationConfidencePanel({ findings }: { findings: Finding[] }) {
  const agg = aggregateVerification(findings);
  const verdicts = agg.verified + agg.refuted;
  return (
    <Panel title={t("증적 신뢰도")}>
      <div className="flex flex-col gap-3 px-4 pb-4">
        {agg.matchRate == null ? (
          <p className="m-0 text-sm text-muted-foreground">{t("독립 검증 기록이 아직 없습니다.")}</p>
        ) : (
          <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <span className="text-3xl font-medium tabular-nums leading-9 text-foreground">{agg.matchRate}%</span>
            <span className="text-sm text-muted-foreground">{t("증적 일치 · 검증 {n}건 중 {v}건", { n: verdicts, v: agg.verified })}</span>
          </div>
        )}
        {(agg.inconclusive > 0 || agg.notVerified > 0) && (
          <p className="m-0 text-xs text-muted-foreground">
            {[agg.inconclusive > 0 ? t("증적 부족 {n}건", { n: agg.inconclusive }) : null, agg.notVerified > 0 ? t("검증 안 됨 {n}건", { n: agg.notVerified }) : null].filter(Boolean).join(" · ")}
          </p>
        )}
        <p className="m-0 text-xs text-muted-foreground">{t(VERIFICATION_NOTE)}</p>
      </div>
    </Panel>
  );
}
