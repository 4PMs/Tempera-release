import { msg, t } from "@/i18n";
import type { TraceSpanCategory } from "@/components/agent-prism/types";
import { LucideIcon } from "@/components/ui/icons";
import type { ReactElement } from "react";

import cn from "classnames";
import { Bot, CircleDot, Plus, Search, ShieldCheck, Wrench } from "@/components/ui/icons";
import { BarChart2, HelpCircle, Link, MoveHorizontal, Zap } from "lucide-react";

import type { ReadonlyProps } from "./ReadonlyProps";

import { Badge, type BadgeProps } from "./Badge";

export type SpanBadgeProps = Omit<
  BadgeProps,
  "iconEnd" | "iconStart" | "label"
> & {
  category: TraceSpanCategory;
};

const categoryContent: Record<
  TraceSpanCategory,
  {
    icon: LucideIcon;
    label: string;
  }
> = {
  agent_invocation: {
    icon: Bot,
    label: msg("에이전트"),
  },
  chain_operation: {
    icon: Link,
    label: msg("단계"),
  },
  create_agent: {
    icon: Plus,
    label: msg("에이전트 생성"),
  },
  embedding: {
    icon: BarChart2,
    label: msg("임베딩"),
  },
  event: {
    icon: CircleDot,
    label: msg("이벤트"),
  },
  guardrail: {
    icon: ShieldCheck,
    label: msg("가드레일"),
  },
  llm_call: {
    icon: Zap,
    label: msg("모델 호출"),
  },
  retrieval: {
    icon: Search,
    label: msg("검색"),
  },
  span: {
    icon: MoveHorizontal,
    label: msg("구간"),
  },
  tool_execution: {
    icon: Wrench,
    label: msg("도구 호출"),
  },
  unknown: {
    icon: HelpCircle,
    label: msg("알 수 없음"),
  },
};

/** Every kind reads the same: a quiet icon and word. The kind is told by the icon, not by a colour of its own. */
const QUIET = "border-0 bg-transparent px-0 text-agentprism-muted-foreground";
/** A tool call is the one that touched the target: a neutral chip, so it stands out from the model's thinking that leads to it. */
const CHIP = "border-0 bg-agentprism-secondary text-agentprism-foreground";

export const SpanBadge = ({
  category,
  className,
  ...props
}: ReadonlyProps<SpanBadgeProps>): ReactElement => {
  const { icon: Icon, label } = categoryContent[category];

  return (
    <Badge
      className={cn(category === "tool_execution" ? CHIP : QUIET, className)}
      iconStart={<Icon className="size-2.5" />}
      {...props}
      label={t(label)}
      unstyled
    />
  );
};
