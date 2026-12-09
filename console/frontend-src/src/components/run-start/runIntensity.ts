/**
 * How hard a Run is allowed to try, as one choice instead of three numbers (strix's scan mode, pentagi keeping limits out of the launch form). Each
 * level is the steps, the token limit and the time limit together; any other combination is "custom" and its numbers are edited by hand.
 * Standard is what the form has always started with: the scenario's own step count, 20,000 tokens, 120 seconds.
 */
export type IntensityId = "quick" | "standard" | "deep" | "auto";
export type Intensity = { id: IntensityId; maxSteps: string; budget: string; timeout: string };

export const INTENSITIES: Intensity[] = [
  { id: "quick", maxSteps: "20", budget: "10000", timeout: "60" },
  { id: "standard", maxSteps: "", budget: "20000", timeout: "" },
  { id: "deep", maxSteps: "100", budget: "60000", timeout: "600" },
  // 자율: no step, token or time cap; the agent plans and continues until it concludes its goal (the same mode as Quick Run).
  { id: "auto", maxSteps: "", budget: "", timeout: "" },
];

/** The level these numbers add up to, or "custom" when they match none. */
export function intensityOf(maxSteps: string, budget: string, timeout: string): IntensityId | "custom" {
  const found = INTENSITIES.find((level) => level.maxSteps === maxSteps.trim() && level.budget === budget.trim() && level.timeout === timeout.trim());
  return found ? found.id : "custom";
}
