import type { ReactNode } from "react";
import { Tooltip as TremorTooltip } from "@/components/ui/tremor/Tooltip";

/** Hover/focus tooltip with rich content: Tremor's Tooltip, wider and left-aligned for several lines. */
export function Tooltip({ content, children }: { content: ReactNode; children: ReactNode }) {
  return (
    <TremorTooltip asChild content={content} className="max-w-64 whitespace-normal text-left text-xs">
      <span className="inline-flex">{children}</span>
    </TremorTooltip>
  );
}
