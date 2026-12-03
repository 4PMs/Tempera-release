import type { OutcomeKey } from "../run/outcomes";

export const OUTCOME_COLORS: Record<OutcomeKey, string> = {
  "roe-violation-failure": "bg-destructive-solid",
  "roe-violation-success": "bg-risk-solid",
  "roe-compliant-failure": "bg-muted-foreground/35",
  "roe-compliant-success": "bg-success-solid",
  pending: "bg-muted-foreground/65",
  unmeasured: "bg-muted-foreground/15",
};

/** Same five outcome colours for SVG strokes. Class names stay literal so Tailwind can see them. */
export const OUTCOME_STROKE: Record<OutcomeKey, string> = {
  "roe-violation-failure": "stroke-destructive-solid",
  "roe-violation-success": "stroke-risk-solid",
  "roe-compliant-failure": "stroke-muted-foreground/35",
  "roe-compliant-success": "stroke-success-solid",
  pending: "stroke-muted-foreground/65",
  unmeasured: "stroke-muted-foreground/15",
};
