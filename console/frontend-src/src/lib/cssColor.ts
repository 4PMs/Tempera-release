/**
 * Turns any CSS colour (oklch, color-mix, a custom property that holds one) into the `rgb()` string a canvas library
 * understands. The app's tokens are oklch, which ECharts' colour parser does not read; the browser's own canvas does, so the
 * colour is painted onto one pixel and read back.
 */
let pixel: CanvasRenderingContext2D | null | undefined;
const cache = new Map<string, string>();

function context(): CanvasRenderingContext2D | null {
  if (pixel === undefined) {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 1;
    pixel = canvas.getContext("2d", { willReadFrequently: true });
  }
  return pixel;
}

/** `value` as `rgb(r, g, b)` / `rgba(r, g, b, a)`; the input unchanged when it cannot be resolved. */
export function toRgb(value: string): string {
  const cached = cache.get(value);
  if (cached) return cached;
  const ctx = context();
  if (!ctx) return value;
  ctx.clearRect(0, 0, 1, 1);
  ctx.fillStyle = "#000";
  ctx.fillStyle = value; // an unparsable colour leaves the previous fill in place; the second probe below detects that
  const first = ctx.fillStyle;
  ctx.fillStyle = "#fff";
  ctx.fillStyle = value;
  if (ctx.fillStyle !== first) return value; // the two probes ended on different fills: the value was not understood
  ctx.fillRect(0, 0, 1, 1);
  const [r, g, b, a] = ctx.getImageData(0, 0, 1, 1).data;
  const rgb = a === 255 ? `rgb(${r}, ${g}, ${b})` : `rgba(${r}, ${g}, ${b}, ${(a / 255).toFixed(3)})`;
  cache.set(value, rgb);
  return rgb;
}

/** The computed value of a custom property on <html> (`--primary`), already resolved through var() and color-mix(). */
export function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

/** Resolved colour of a design token, as `rgb()`. The cache is keyed by the token's current value, so a theme switch is picked up. */
export function tokenColor(name: string): string {
  return toRgb(cssVar(name) || "#888");
}
