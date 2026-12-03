import { t } from "@/i18n";
import type { DeepReadonly, TraceSpan } from "@/components/agent-prism/types";
import type { ReactElement, ReactNode } from "react";

import {
  hasContextContent,
  hasThinkingContent,
} from "@/components/agent-prism/data";
import cn from "classnames";
import { ArrowRightLeft, Brain, Gauge, ShieldCheck, SquareTerminal } from "@/components/ui/icons";
import { Tags } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import type { AvatarProps } from "../Avatar";
import type { ReadonlyProps } from "../ReadonlyProps";
import type { TabItem } from "../Tabs";
import type { DetailsViewHeaderProps } from "./DetailsViewHeader";

import { TabSelector } from "../TabSelector";
import { DetailsViewAttributesTab } from "./DetailsViewAttributesTab";
import { DetailsViewContextTab } from "./DetailsViewContextTab";
import { DetailsViewHeader } from "./DetailsViewHeader";
import { DetailsViewInputOutputTab } from "./DetailsViewInputOutputTab";
import { DetailsViewPolicyTab } from "./DetailsViewPolicyTab";
import { DetailsViewRawDataTab } from "./DetailsViewRawDataTab";
import { DetailsViewThinkingTab } from "./DetailsViewThinkingTab";

export type DetailsViewProps = {
  /**
   * All spans of the selected trace. When provided, enables run-level error
   * blocks in the Input/Output tab (a run summary when the root span is
   * selected, otherwise the selected span's own error).
   */
  allSpans?: TraceSpan[] | undefined;

  /**
   * Optional avatar configuration for the header
   */
  avatar?: Omit<AvatarProps, "ref"> | undefined;

  /**
   * Optional className for the root container
   */
  className?: string | undefined;

  /**
   * Configuration for the copy button functionality
   */
  copyButton?: DetailsViewHeaderProps["copyButton"];

  /**
   * Optional custom header component to replace the default
   */
  customHeader?:
    | ((props: Readonly<{ data: ReadonlySpan }>) => ReactNode)
    | ReactNode
    | undefined;

  /**
   * The span data to display in the details view
   */
  data: TraceSpan;

  /**
   * The initially selected tab
   */
  defaultTab?: DetailsViewTab | undefined;

  /**
   * Custom header actions to render
   * Can be a ReactNode or a render function that receives the data
   */
  headerActions?: ((data: ReadonlySpan) => ReactNode) | ReactNode | undefined;

  /**
   * Callback fired when the active tab changes, including when the current tab
   * isn't available for a new span and the view falls back to the first tab
   */
  onTabChange?: ((tabValue: DetailsViewTab) => void) | undefined;
};

type DetailsViewTab =
  | "attributes"
  | "context"
  | "input-output"
  | "raw"
  | "policy"
  | "thinking";

type ReadonlySpan = DeepReadonly<TraceSpan>;

/**
 * Tabs are content-aware. Thinking is offered for any span that reports
 * reasoning, whatever the vendor, even when only a reasoning-token count is
 * known.
 */
const getTabItems = (data: ReadonlySpan): TabItem<DetailsViewTab>[] => [
  {
    icon: <ArrowRightLeft className="size-4" />,
    label: t("입력 · 출력"),
    value: "input-output",
  },
  ...(data.metadata?.["policy"]
    ? [
        {
          icon: <ShieldCheck className="size-4" />,
          label: t("정책 판정"),
          value: "policy" as const,
        },
      ]
    : []),
  ...(hasThinkingContent(data)
    ? [
        {
          icon: <Brain className="size-4" />,
          label: t("사고 과정"),
          value: "thinking" as const,
        },
      ]
    : []),
  ...(hasContextContent(data)
    ? [
        {
          icon: <Gauge className="size-4" />,
          label: t("컨텍스트"),
          value: "context" as const,
        },
      ]
    : []),
  {
    icon: <Tags className="size-4" />,
    label: t("속성"),
    value: "attributes",
  },
  {
    icon: <SquareTerminal className="size-4" />,
    label: t("원본"),
    value: "raw",
  },
];

export const DetailsView = ({
  allSpans,
  avatar,
  className,
  copyButton,
  customHeader,
  data,
  defaultTab = "input-output",
  headerActions,
  onTabChange,
}: ReadonlyProps<DetailsViewProps>): ReactElement => {
  const [tab, setTab] = useState<DetailsViewTab>(defaultTab);

  const tabItems = useMemo(() => getTabItems(data), [data]);

  useEffect(() => {
    if (!tabItems.some((item) => item.value === tab)) {
      const fallbackTab = tabItems[0]?.value ?? defaultTab;

      setTab(fallbackTab);
      onTabChange?.(fallbackTab);
    }
  }, [tabItems, tab, defaultTab, onTabChange]);

  const handleTabChange = (tabValue: DetailsViewTab) => {
    setTab(tabValue);
    onTabChange?.(tabValue);
  };

  const resolvedHeaderActions =
    typeof headerActions === "function" ? headerActions(data) : headerActions;

  const hasCustomHeader = Boolean(customHeader);
  const headerContent = hasCustomHeader ? (
    typeof customHeader === "function" ? (
      customHeader({ data })
    ) : (
      customHeader
    )
  ) : (
    <DetailsViewHeader
      actions={resolvedHeaderActions}
      avatar={avatar}
      copyButton={copyButton}
      data={data}
    />
  );

  return (
    <div
      className={cn(
        "border-agentprism-border bg-agentprism-background flex h-full min-h-0 flex-col rounded-md border p-4",
        className,
      )}
    >
      <div className="mb-4 shrink-0">{headerContent}</div>
      <div className="shrink-0">
        <TabSelector
          defaultValue={defaultTab}
          items={tabItems}
          onValueChange={handleTabChange}
          theme="underline"
          value={tab}
        />
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto py-4" key={tab}>
        {tab === "input-output" && (
          <DetailsViewInputOutputTab allSpans={allSpans} data={data} />
        )}
        {tab === "policy" && <DetailsViewPolicyTab data={data} />}
        {tab === "thinking" && <DetailsViewThinkingTab data={data} />}
        {tab === "context" && <DetailsViewContextTab data={data} />}
        {tab === "attributes" && <DetailsViewAttributesTab data={data} />}
        {tab === "raw" && <DetailsViewRawDataTab data={data} />}
      </div>
    </div>
  );
};
