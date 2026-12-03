import type { Stage } from "../live/stageModel";
import type { StepRow } from "./analysisModel";

/** A stage of the Run with the rows (steps with their verdicts) in it. */
export type StagedRows = Stage & { rows: StepRow[] };
