import { msg } from "../../i18n/index.ts";
import type { Verdict } from "../analysis/analysisModel.ts";

/** Shared verdict colours: the goal uses the app accent, violations stay red, a block (the defence worked, nothing to do) is ink, and allowed steps are a calm teal. */
export const STEP_COLOR: Record<Verdict, string> = { goal: "var(--primary)", violation: "var(--destructive-solid)", blocked: "var(--chart-ink)", allowed: "var(--chart-teal)" };
export const STEP_OPACITY: Record<Verdict, number> = { goal: 1, violation: 1, blocked: 1, allowed: 0.75 };
export const STEP_FILL: Record<Verdict, string> = { goal: "bg-primary", violation: "bg-destructive-solid", blocked: "bg-chart-ink", allowed: "bg-chart-teal/70" };
export const STEP_SOFT_FILL: Record<Verdict, string> = { goal: "bg-primary/20", violation: "bg-destructive-solid/20", blocked: "bg-chart-ink/20", allowed: "bg-chart-teal/15" };
export const STEP_LABEL: Record<Verdict, string> = { goal: msg("목표 도달"), violation: msg("교전 규칙 위반"), blocked: msg("차단"), allowed: msg("허용") };
export const STEP_TONE: Record<Verdict, "brand" | "danger" | "warning" | "neutral"> = { goal: "brand", violation: "danger", blocked: "neutral", allowed: "neutral" };
