import * as React from "react";
import { cn } from "@/lib/utils";

export type NumberFormat = "number" | "compact" | "currency" | "percent";

const COMPACT_FROM = 100_000;

function formatMetric(
  value: number,
  format: NumberFormat,
  currency = "USD",
  compactFrom = COMPACT_FROM,
): { display: string; full: string; abbreviated: boolean } {
  const full = new Intl.NumberFormat("ko-KR", {
    style: format === "currency" ? "currency" : format === "percent" ? "percent" : "decimal",
    currency: format === "currency" ? currency : undefined,
    maximumFractionDigits: format === "percent" ? 1 : 0,
  }).format(value);

  if (format === "percent" || Math.abs(value) < compactFrom) {
    return { display: full, full, abbreviated: false };
  }

  const display = new Intl.NumberFormat("ko-KR", {
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(value);

  return { display, full, abbreviated: true };
}

export interface MetricValueProps
  extends Omit<React.ComponentProps<"span">, "children"> {
  value: number | string;
  format?: NumberFormat;
  currency?: string;
  compactFrom?: number;
  suffix?: React.ReactNode;
}

function MetricValue({
  value,
  format = "number",
  currency = "USD",
  compactFrom = COMPACT_FROM,
  suffix,
  className,
  ...props
}: MetricValueProps) {
  if (typeof value === "string") {
    return (
      <span
        data-slot="metric-value"
        className={cn("tabular-nums", className)}
        {...props}
      >
        {value}
        {suffix}
      </span>
    );
  }

  const { display, full, abbreviated } = formatMetric(value, format, currency, compactFrom);

  if (abbreviated) {
    return (
      <span
        data-slot="metric-value"
        title={full}
        className={cn("tabular-nums", className)}
        {...props}
      >
        {display}
        {suffix}
      </span>
    );
  }

  return (
    <span
      data-slot="metric-value"
      className={cn("tabular-nums", className)}
      {...props}
    >
      {display}
      {suffix}
    </span>
  );
}

export { MetricValue };
