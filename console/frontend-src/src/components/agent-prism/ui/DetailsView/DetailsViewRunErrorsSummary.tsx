import { t } from "@/i18n";
import type { RunErrorEntry } from "@/components/agent-prism/data";
import type { ReactElement } from "react";

import { formatRunErrorsForAgent } from "@/components/agent-prism/data";
import { useMemo } from "react";

import type { ReadonlyProps } from "../ReadonlyProps";

import { CollapsibleSection } from "../CollapsibleSection";
import { CopyButton } from "../CopyButton";
import { ErrorCountBadge } from "../ErrorCountBadge";
import { DetailsViewErrorEntryList } from "./DetailsViewErrorEntryList";

type DetailsViewRunErrorsSummaryProps = {
  entries: RunErrorEntry[];
};

/**
 * Collapsible "Run errors" section listing every failed span in the run, with
 * a total count badge and a copy-all-for-agent button.
 */
export const DetailsViewRunErrorsSummary = ({
  entries,
}: ReadonlyProps<DetailsViewRunErrorsSummaryProps>): null | ReactElement => {
  const agentContent = useMemo(
    () => formatRunErrorsForAgent(entries),
    [entries],
  );

  if (entries.length === 0) return null;

  return (
    <CollapsibleSection
      contentClassName="pb-1"
      defaultOpen
      rightContent={
        <div className="flex items-center gap-1">
          <CopyButton content={agentContent} label="all errors for agent" />
          <ErrorCountBadge count={entries.length} />
        </div>
      }
      title={t("문제가 있던 단계")}
      triggerClassName="text-agentprism-foreground"
    >
      <DetailsViewErrorEntryList entries={entries} />
    </CollapsibleSection>
  );
};
