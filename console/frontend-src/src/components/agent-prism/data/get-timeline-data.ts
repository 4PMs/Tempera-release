import type { TraceSpan } from "@/components/agent-prism/types";

import { getDurationMs } from "./get-duration-ms";

export const getTimelineData = ({
  maxEnd,
  minStart,
  spanCard,
}: {
  readonly maxEnd: number;
  readonly minStart: number;
  readonly spanCard: Readonly<Pick<TraceSpan, "endTime" | "startTime">>;
}): { durationMs: number; startPercent: number; widthPercent: number } => {
  const startMs = +spanCard.startTime;
  const totalRange = maxEnd - minStart;
  const durationMs = getDurationMs(spanCard);
  const startPercent = ((startMs - minStart) / totalRange) * 100;
  const widthPercent = (durationMs / totalRange) * 100;

  return {
    durationMs,
    startPercent,
    widthPercent,
  };
};
