import assert from "node:assert/strict";
import { PALETTE_TOKENS, baseOption, categoryAxis, paletteFrom, valueAxis } from "./chartTheme.ts";

// A fake "browser": every token resolves to a recognisable colour, so a wrong mapping shows up by name.
const read = (token) => `rgb(${token})`;
const palette = paletteFrom(read);

for (const [key, token] of Object.entries(PALETTE_TOKENS)) assert.equal(palette[key], `rgb(${token})`, `${key} comes from ${token}`);
assert.equal(palette.neutral, "rgb(--muted-foreground)");
assert.equal(palette.series.length, 6);
assert.equal(new Set(palette.series.slice(0, 5)).size, 5, "the categorical colours are distinct");
assert.equal(palette.series[0], palette.primary, "the first series is the brand colour");

const base = baseOption(palette);
assert.equal(base.backgroundColor, "transparent", "a chart sits on whatever surface the page gives it");
assert.equal(base.tooltip.backgroundColor, palette.surface);
assert.equal(base.tooltip.confine, true, "a tooltip never leaves its card");
assert.equal(base.aria.enabled, true);

assert.deepEqual(categoryAxis(palette, ["a", "b"]).data, ["a", "b"]);
assert.equal(valueAxis(palette).minInterval, 1, "the charts count things: no fractional ticks");
assert.equal(valueAxis(palette).splitLine.lineStyle.color, palette.border);
console.log("chartTheme tests passed");
