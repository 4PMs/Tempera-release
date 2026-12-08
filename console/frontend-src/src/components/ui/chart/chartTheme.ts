import type { EChartsOption } from "echarts";

/** Every colour a chart uses, as concrete `rgb()` strings. Built from the design tokens so both themes follow the app. */
export type ChartPalette = {
  text: string;
  /** The ink of measured values (bars, lines): no hue, steps down from the text colour. */
  ink: string;
  /** A step that went as planned (an allowed request). */
  teal: string;
  muted: string;
  border: string;
  surface: string;
  primary: string;
  success: string;
  danger: string;
  warning: string;
  /** Between warning and danger: the outcome "reached within the rules". */
  risk: string;
  info: string;
  neutral: string;
  /** Colours that only tell categories apart (see the note in tailwind.css). */
  sky: string;
  purple: string;
  orange: string;
  green: string;
  /** Categorical colours for series with no semantic meaning, in order. */
  series: string[];
};

/** The token behind each palette colour. `read` turns a token name into a colour (the browser, or a fake in tests). */
export const PALETTE_TOKENS = {
  text: "--foreground",
  ink: "--chart-ink",
  teal: "--chart-teal",
  muted: "--muted-foreground",
  border: "--border",
  surface: "--popover",
  primary: "--primary",
  success: "--success-solid",
  danger: "--destructive-solid",
  warning: "--warning-solid",
  risk: "--risk-solid",
  info: "--info-solid",
  sky: "--cb-sky",
  purple: "--cb-purple",
  orange: "--cb-orange",
  green: "--cb-green",
} as const;

export function paletteFrom(read: (token: string) => string): ChartPalette {
  const colors = Object.fromEntries(Object.entries(PALETTE_TOKENS).map(([key, token]) => [key, read(token)])) as Record<keyof typeof PALETTE_TOKENS, string>;
  const neutral = read("--muted-foreground");
  return { ...colors, neutral, series: [colors.primary, colors.info, colors.success, colors.warning, colors.danger, neutral] };
}

/** `rgb(r, g, b)` (what `tokenColor` returns) with an alpha, for tinted fills. Anything else is returned unchanged. */
export function withAlpha(color: string, alpha: number): string {
  const match = /^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/.exec(color);
  return match ? `rgba(${match[1]}, ${match[2]}, ${match[3]}, ${alpha})` : color;
}

/** The app's font stack as a real family list: canvas text drops the whole font (the size too) when the family is `inherit`. */
/** The monospace stack of the app (`--font-mono`) for canvas text, which cannot read the variable. */
export const CHART_MONO = '"JetBrains Mono Variable", "JetBrains Mono", "D2Coding", ui-monospace, SFMono-Regular, Consolas, monospace';

export const CHART_FONT = '"Pretendard Variable", Pretendard, -apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif';

/** Options every chart shares: no background, the app's font and text colours, a tooltip styled like the app's popovers. */
export function baseOption(p: ChartPalette): EChartsOption {
  return {
    backgroundColor: "transparent",
    color: p.series,
    textStyle: { color: p.muted, fontFamily: CHART_FONT, fontSize: 12 },
    animationDuration: 300,
    aria: { enabled: true },
    tooltip: {
      backgroundColor: p.surface,
      borderColor: p.border,
      borderWidth: 1,
      padding: [8, 10],
      textStyle: { color: p.text, fontSize: 12 },
      extraCssText: "border-radius: 6px; box-shadow: 0 4px 6px -1px rgb(0 0 0 / 0.1), 0 2px 4px -2px rgb(0 0 0 / 0.1);",
      // In <body>, not in the chart box: a card or the chart box would cut a tall tooltip off. `confine` then keeps it inside the window.
      appendToBody: true,
      confine: true,
    },
  };
}

/** A category (x) axis with quiet lines and labels. */
export function categoryAxis(p: ChartPalette, data: string[]) {
  return {
    type: "category" as const,
    data,
    axisLine: { lineStyle: { color: p.border } },
    axisTick: { show: false },
    axisLabel: { color: p.muted, hideOverlap: true },
  };
}

/** A value (y) axis with faint dashed grid lines, whole numbers only (these charts count things). */
export function valueAxis(p: ChartPalette) {
  return {
    type: "value" as const,
    minInterval: 1,
    axisLine: { show: false },
    axisTick: { show: false },
    axisLabel: { color: p.muted },
    splitLine: { lineStyle: { color: p.border, type: "dashed" as const } },
  };
}

/** Plot margins that leave room for the axis labels and nothing more. */
export const GRID = { left: 8, right: 8, top: 16, bottom: 4, containLabel: true } as const;

const escapeHtml = (text: string) => text.replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char] as string);

/**
 * The body of a chart tooltip in the form of Tremor's ChartTooltip: a title line, a rule, then a row per value with a short colour
 * bar, the label and the value. A chart that uses it also sets `tooltip.padding: 0`, since the padding is part of the markup.
 */
export function chartTooltip(p: ChartPalette, title: string, rows: { color: string; label: string; value: string }[]): string {
  const row = (item: { color: string; label: string; value: string }) =>
    `<div style="display:flex;align-items:center;justify-content:space-between;gap:32px"><span style="display:flex;align-items:center;gap:8px;white-space:nowrap;color:${p.muted}"><i style="display:block;width:14px;height:3px;border-radius:9999px;background:${item.color}"></i>${escapeHtml(item.label)}</span><span style="white-space:nowrap;font-weight:500;font-variant-numeric:tabular-nums;color:${p.text}">${escapeHtml(item.value)}</span></div>`;
  return `<div style="font-size:14px;line-height:20px"><div style="max-width:280px;white-space:normal;padding:8px 16px;border-bottom:1px solid ${p.border};font-weight:500;color:${p.text}">${escapeHtml(title)}</div><div style="display:flex;flex-direction:column;gap:4px;padding:8px 16px">${rows.map(row).join("")}</div></div>`;
}
