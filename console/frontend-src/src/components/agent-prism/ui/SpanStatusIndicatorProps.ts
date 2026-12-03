import type { TraceSpanStatus } from "@/components/agent-prism/types";

export type SpanStatusIndicatorProps = {
  status: TraceSpanStatus;
  title: string;
};
