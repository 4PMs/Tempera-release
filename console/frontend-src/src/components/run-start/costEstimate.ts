/**
 * What a start may cost at most: every Run uses its whole token limit. Only Claude models have a price here (per million tokens, USD); a model without
 * one is left out and reported, since a made-up price would read as a fact. An agent reads far more than it writes, so the limit is split 90% input,
 * 10% output.
 */
const PRICE: Record<string, { input: number; output: number }> = {
  opus: { input: 15, output: 75 },
  sonnet: { input: 3, output: 15 },
  haiku: { input: 0.8, output: 4 },
};
const INPUT_SHARE = 0.9;

const tier = (model: string) => {
  const name = model.toLowerCase();
  if (!name.includes("claude")) return undefined;
  return PRICE[Object.keys(PRICE).find((key) => name.includes(key)) ?? ""];
};

export type CostEstimate = { usd: number; unpriced: string[] } | null;

/** `runsPerModel` is every Run one model gets (scenarios x repeats x workers); null when there is no token limit to base it on. */
export function estimateCost(models: string[], runsPerModel: number, tokenLimit: number): CostEstimate {
  if (!(tokenLimit > 0) || !(runsPerModel > 0) || models.length === 0) return null;
  let usd = 0;
  const unpriced: string[] = [];
  for (const model of models) {
    const price = tier(model);
    if (!price) { unpriced.push(model); continue; }
    usd += runsPerModel * tokenLimit * (INPUT_SHARE * price.input + (1 - INPUT_SHARE) * price.output) / 1_000_000;
  }
  return { usd, unpriced };
}
