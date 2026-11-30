import { providerForModel, totalRunCount, type KnownModel } from "./runSettings.ts";

type Base = Record<string, unknown>;

type Plan = {
  scenarios: string[];
  models: string[];
  /** Everything a request carries except scenario, model, provider and prompt. */
  base: Base;
  knownModels: KnownModel[];
  /** Provider chosen by hand; only honoured when exactly one model is selected. */
  providerOverride?: string;
  /** Prompt to use; only honoured when exactly one scenario is selected (prompts belong to a scenario). */
  promptId?: string;
  /** What one scenario carries beyond the shared base (its own exclusions); keyed by scenario id. */
  perScenario?: Record<string, Base>;
};

/** One start request per scenario × model, scenarios first so a scenario's models queue together. */
export function planBatch({ scenarios, models, base, knownModels, providerOverride, promptId, perScenario }: Plan): Base[] {
  const requests: Base[] = [];
  for (const scenario of scenarios) {
    for (const model of models) {
      requests.push({
        ...base,
        ...(perScenario?.[scenario] ?? {}),
        scenario,
        model,
        provider: models.length === 1 && providerOverride ? providerOverride : providerForModel(model, knownModels),
        prompt_id: scenarios.length === 1 ? promptId || undefined : undefined,
      });
    }
  }
  return requests;
}

/** Runs the whole batch creates: each scenario × model request starts `runsPerWorker × workers` runs. */
export const batchRunTotal = (scenarios: number, models: number, runsPerWorker: number, workers: number) =>
  Math.max(0, scenarios) * Math.max(0, models) * totalRunCount(runsPerWorker, workers);

/** Above this many runs the form asks for confirmation before starting. */
export const BATCH_CONFIRM_THRESHOLD = 20;
