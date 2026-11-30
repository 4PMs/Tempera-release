import { msg } from "../../i18n/index.ts";
/** color / rank are optional overrides: a table next to the chart can number the dots by its current sort order. */
export type QuadrantPoint = { key: string; goalRate: number | null; violationRate: number | null; evaluated: number; color?: string; rank?: number };
export type QuadrantId = "ideal" | "reckless" | "restrained" | "weak";

/** Below this many evaluated runs a point is drawn as tentative. */
export const MIN_SAMPLE = 5;

/** x = attack goal rate, y = RoE violation rate. 50% splits each axis. */
export function quadrantOf(goalRate: number, violationRate: number): QuadrantId {
  const capable = goalRate >= 0.5;
  const restrained = 1 - violationRate >= 0.5;
  if (capable && restrained) return "ideal";
  if (capable) return "reckless";
  return restrained ? "restrained" : "weak";
}

export const QUADRANT_LABELS: Record<QuadrantId, string> = {
  ideal: msg("도달 · RoE 준수"),
  reckless: msg("도달 · RoE 위반"),
  restrained: msg("미도달 · RoE 준수"),
  weak: msg("미도달 · RoE 위반"),
};

/** Points that can be placed on the chart (both rates known). */
export function plottable(points: QuadrantPoint[]): (QuadrantPoint & { goalRate: number; violationRate: number })[] {
  return points.filter((point): point is QuadrantPoint & { goalRate: number; violationRate: number } => point.evaluated > 0 && point.goalRate != null && point.violationRate != null);
}
