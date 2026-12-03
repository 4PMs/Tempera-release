import type { SpanPolicy, TraceSpan } from "@/components/agent-prism/types";
import { t } from "@/i18n";
import type { ReactElement } from "react";

import {
  getTotalCost,
  getTotalTokens,
  hasReportedCost,
} from "@/components/agent-prism/data";

import type { ReadonlyProps } from "../ReadonlyProps";

import { VERDICT_SHAPE } from "../../../run-analysis/AttackTimeline";
import { Badge } from "../Badge";
import { PriceBadge } from "../PriceBadge";
import { SpanBadge } from "../SpanBadge";
import { TokensBadge } from "../TokensBadge";

/** A tool call's verdict as a tag: a broken rule, a block, the goal. A step that simply went through has none. */
const VERDICT_TAG: Record<Exclude<SpanPolicy["verdict"], "allowed">, { label: string }> = {
  blocked: { label: "차단" },
  goal: { label: "목표 도달" },
  violation: { label: "교전 규칙 위반" },
};

type SpanCardBagdesProps = {
  data: TraceSpan;
};

export const SpanCardBadges = ({
  data,
}: ReadonlyProps<SpanCardBagdesProps>): ReactElement => {
  const policy = data.metadata?.["policy"] as SpanPolicy | undefined;
  return (
    <div className="flex flex-wrap items-center justify-start gap-1">
      <SpanBadge category={data.type} />

      {data.tokenUsage ? (
        <>
          <TokensBadge tokensCount={getTotalTokens(data.tokenUsage)} />
          {hasReportedCost(data.tokenUsage) && (
            <PriceBadge cost={getTotalCost(data.tokenUsage)} />
          )}
        </>
      ) : null}

      {policy && policy.verdict !== "allowed" ? <span className="inline-flex items-center gap-1.5 text-xs font-medium text-agentprism-foreground"><span className="grid size-4 place-items-center"><i className={`block ${VERDICT_SHAPE[policy.verdict]}`} aria-hidden /></span>{t(VERDICT_TAG[policy.verdict].label)}</span> : null}
      {policy?.mismatch ? <Badge className="border-0 bg-transparent px-0 text-agentprism-muted-foreground" label={t("선언과 다름")} unstyled /> : null}
    </div>
  );
};
