// Source: Tremor Raw (https://github.com/tremorlabs/tremor). Tremor's colour keys are kept, but each points at the console's muted chart palette (--chart-*).
// Tremor chartColors [v0.1.0]

export type ColorUtility = "bg" | "stroke" | "fill" | "text"

export const chartColors = {
  blue: {
    bg: "bg-chart-blue",
    stroke: "stroke-chart-blue",
    fill: "fill-chart-blue",
    text: "text-chart-blue",
  },
  emerald: {
    bg: "bg-chart-green",
    stroke: "stroke-chart-green",
    fill: "fill-chart-green",
    text: "text-chart-green",
  },
  violet: {
    bg: "bg-chart-violet",
    stroke: "stroke-chart-violet",
    fill: "fill-chart-violet",
    text: "text-chart-violet",
  },
  amber: {
    bg: "bg-chart-amber",
    stroke: "stroke-chart-amber",
    fill: "fill-chart-amber",
    text: "text-chart-amber",
  },
  gray: {
    bg: "bg-chart-gray",
    stroke: "stroke-chart-gray",
    fill: "fill-chart-gray",
    text: "text-chart-gray",
  },
  cyan: {
    bg: "bg-chart-cyan",
    stroke: "stroke-chart-cyan",
    fill: "fill-chart-cyan",
    text: "text-chart-cyan",
  },
  pink: {
    bg: "bg-chart-rose",
    stroke: "stroke-chart-rose",
    fill: "fill-chart-rose",
    text: "text-chart-rose",
  },
  lime: {
    bg: "bg-chart-olive",
    stroke: "stroke-chart-olive",
    fill: "fill-chart-olive",
    text: "text-chart-olive",
  },
  fuchsia: {
    bg: "bg-chart-plum",
    stroke: "stroke-chart-plum",
    fill: "fill-chart-plum",
    text: "text-chart-plum",
  },
  red: {
    bg: "bg-chart-red",
    stroke: "stroke-chart-red",
    fill: "fill-chart-red",
    text: "text-chart-red",
  },
  orange: {
    bg: "bg-chart-orange",
    stroke: "stroke-chart-orange",
    fill: "fill-chart-orange",
    text: "text-chart-orange",
  },
  ink: {
    bg: "bg-chart-ink",
    stroke: "stroke-chart-ink",
    fill: "fill-chart-ink",
    text: "text-chart-ink",
  },
  // A quiet grey for what has no value yet (an unscored weakness). Not part of the default rotation below.
  muted: {
    bg: "bg-muted-foreground/30",
    stroke: "stroke-muted-foreground/30",
    fill: "fill-muted-foreground/30",
    text: "text-muted-foreground",
  },
} as const satisfies {
  [color: string]: {
    [key in ColorUtility]: string
  }
}

export type AvailableChartColorsKeys = keyof typeof chartColors

export const AvailableChartColors: AvailableChartColorsKeys[] = (
  Object.keys(chartColors) as Array<AvailableChartColorsKeys>
).filter((key) => key !== "muted")

export const constructCategoryColors = (
  categories: string[],
  colors: AvailableChartColorsKeys[],
): Map<string, AvailableChartColorsKeys> => {
  const categoryColors = new Map<string, AvailableChartColorsKeys>()
  categories.forEach((category, index) => {
    categoryColors.set(category, colors[index % colors.length])
  })
  return categoryColors
}

export const getColorClassName = (
  color: AvailableChartColorsKeys,
  type: ColorUtility,
): string => {
  const fallbackColor = {
    bg: "bg-chart-gray",
    stroke: "stroke-chart-gray",
    fill: "fill-chart-gray",
    text: "text-chart-gray",
  }
  return chartColors[color]?.[type] ?? fallbackColor[type]
}
