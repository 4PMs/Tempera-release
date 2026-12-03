import * as React from "react";
import { cn } from "@/lib/utils";

export type Tone = "success" | "danger" | "warning" | "info" | "neutral" | "brand" | "purple";

/** Subtle tinted chip. One shape and one colour recipe for every status in the console. */
export const TONE_BADGE: Record<Tone, string> = {
  success: "bg-success-solid/10 text-success ring-success-solid/25",
  danger: "bg-destructive-solid/10 text-destructive ring-destructive-solid/25",
  warning: "bg-warning-solid/10 text-warning ring-warning-solid/25",
  info: "bg-info-solid/10 text-info ring-info-solid/25",
  brand: "bg-primary/10 text-primary ring-primary/25",
  neutral: "bg-secondary text-muted-foreground ring-border",
  /** A category with no severity, the console's categorical purple (see --cb-purple). */
  purple: "bg-[var(--cb-purple)]/12 text-foreground ring-[var(--cb-purple)]/35",
};

export const TONE_TEXT: Record<Tone, string> = {
  success: "text-success",
  danger: "text-destructive",
  warning: "text-warning",
  info: "text-info",
  brand: "text-primary",
  neutral: "text-foreground",
  purple: "text-foreground",
};

export const TONE_DOT: Record<Tone, string> = {
  success: "bg-success-solid",
  danger: "bg-destructive-solid",
  warning: "bg-warning-solid",
  info: "bg-info-solid",
  brand: "bg-primary",
  neutral: "bg-muted-foreground/50",
  purple: "bg-[var(--cb-purple)]",
};

function Badge({ tone = "neutral", className, ...props }: React.ComponentProps<"span"> & { tone?: Tone }) {
  return <span className={cn("inline-flex h-5 items-center gap-1 whitespace-nowrap rounded-md px-1.5 text-xs font-medium ring-1 ring-inset [&_svg]:size-3", TONE_BADGE[tone], className)} {...props} />;
}

export { Badge };
