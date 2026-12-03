import * as React from "react";
import { Minus, TrendingDown, TrendingUp } from "@/components/ui/icons";
import { cn } from "@/lib/utils";

export type DeltaDirection = "up" | "down" | "flat";

export function getDeltaDirection(delta: number | undefined): DeltaDirection {
  if (delta === undefined || delta === 0 || !Number.isFinite(delta)) return "flat";
  return delta > 0 ? "up" : "down";
}

const directionIcon: Record<DeltaDirection, React.ElementType> = {
  up: TrendingUp,
  down: TrendingDown,
  flat: Minus,
};

export interface DeltaBadgeProps extends React.ComponentProps<"span"> {
  delta: number;
  invert?: boolean;
  variant?: "outline" | "soft" | "text";
  showIcon?: boolean;
}

function DeltaBadge({
  delta,
  invert = false,
  variant = "outline",
  showIcon = true,
  className,
  children,
  ...props
}: DeltaBadgeProps) {
  const direction = getDeltaDirection(delta);
  const positive = direction === "flat" ? null : (direction === "up") !== invert;
  const Icon = directionIcon[direction];

  return (
    <span
      data-slot="delta-badge"
      data-direction={direction}
      data-positive={positive}
      className={cn(
        "inline-flex items-center gap-1 text-xs font-medium tabular-nums",
        variant === "outline" && "rounded-md border px-1.5 py-0.5",
        variant === "soft" && "rounded-md px-1.5 py-0.5",
        variant === "soft" && positive === true && "bg-success-solid/10",
        variant === "soft" && positive === false && "bg-destructive-solid/10",
        variant === "soft" && positive === null && "bg-muted",
        positive === true && "text-success",
        positive === false && "text-destructive",
        positive === null && "text-muted-foreground",
        className,
      )}
      {...props}
    >
      {showIcon ? <Icon className="size-3" aria-hidden="true" /> : null}
      {children ?? (Number.isFinite(delta)
        ? new Intl.NumberFormat("en-US", {
            style: "percent",
            signDisplay: "exceptZero",
            maximumFractionDigits: 1,
            minimumFractionDigits: 1,
          }).format(delta)
        : "—")}
    </span>
  );
}

export { DeltaBadge };
