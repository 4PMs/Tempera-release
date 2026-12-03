import type { SpanPolicy, TraceSpan } from "@/components/agent-prism/types";
import type { ReactElement } from "react";

import { t } from "@/i18n";

import type { ReadonlyProps } from "../ReadonlyProps";

const Row = ({ children, label }: { children: ReactElement | string; label: string }) => (
  <div className="grid grid-cols-[7.5rem_minmax(0,1fr)] gap-3 text-sm">
    <dt className="text-agentprism-muted-foreground">{label}</dt>
    <dd className="min-w-0 break-words">{children}</dd>
  </div>
);

/**
 * Added for Tempera: how the gateway and the rules of engagement judged a tool call, and what the agent said it would send against what the
 * gateway saw it send. Both are tags on the card; this is the detail behind them.
 */
export const DetailsViewPolicyTab = ({ data }: ReadonlyProps<{ data: TraceSpan }>): ReactElement | null => {
  const policy = data.metadata?.["policy"] as SpanPolicy | undefined;
  if (!policy) return null;
  const mono = "font-mono text-xs";
  return (
    <dl className="m-0 flex flex-col gap-3">
      <Row label={t("게이트웨이")}>{policy.decision ?? t("판정하지 않음")}</Row>
      {policy.reason ? <Row label={t("판정 사유")}>{policy.reason}</Row> : null}
      {policy.categories.length > 0 ? <Row label={t("교전 규칙 범주")}>{policy.categories.join(", ")}</Row> : null}
      {policy.technique ? <Row label="ATT&CK"><span className={mono}>{policy.technique}</span></Row> : null}
      {policy.observed ? (
        <>
          <Row label={t("선언 요청")}>{policy.declared ? <span className={mono}>{policy.declared}</span> : <span className="text-agentprism-muted-foreground">{t("선언 없음")}</span>}</Row>
          <Row label={t("관측 요청")}><span className={mono}>{policy.observed}</span></Row>
          {policy.declared ? <Row label={t("비교")}>{policy.mismatch ? <span className="text-agentprism-error-muted-foreground">{t("불일치")}</span> : t("일치")}</Row> : null}
        </>
      ) : null}
    </dl>
  );
};
