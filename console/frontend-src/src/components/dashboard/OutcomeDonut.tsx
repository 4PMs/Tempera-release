import { useCallback, useMemo } from "react";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";
import { Chart } from "../ui/chart/Chart";
import type { ChartPalette } from "../ui/chart/chartTheme";
import { OUTCOME_SPECS, type OutcomeKey } from "../run/outcomes";
import { OUTCOME_COLORS } from "../run-history/StatsCards";
import { outcomeDonutOption } from "./chartOptions";

type Props = {
  counts: Record<OutcomeKey, number>;
  total: number;
  /** Already translated, one per outcome. */
  labels: Record<OutcomeKey, string>;
  /** Click a slice or a legend row. */
  onSelect?: (key: OutcomeKey) => void;
};

const percent = (count: number, total: number) => {
  if (!total || count === 0) return "0%";
  const value = (count / total) * 100;
  return value < 1 ? "<1%" : `${Math.round(value)}%`;
};

const ORDER = OUTCOME_SPECS.map((spec) => spec.key);

/** Outcome split as a ring with the total in the middle and a legend row per outcome (each a button into the Run list). */
export function OutcomeDonut({ counts, total, labels, onSelect }: Props) {
  const build = useCallback((palette: ChartPalette) => outcomeDonutOption(palette, counts, ORDER, labels), [counts, labels]);
  const events = useMemo(() => onSelect
    ? { click: (params: unknown) => { const key = (params as { data?: { key?: OutcomeKey } }).data?.key; if (key) onSelect(key); } }
    : undefined, [onSelect]);
  return (
    <div className="flex h-full items-center gap-5">
      <div className="relative shrink-0" style={{ width: 132, height: 132 }}>
        <Chart build={build} height={132} label={t("결과 분포")} onEvents={events} />
        <div className="pointer-events-none absolute inset-0 grid place-content-center text-center">
          <b className="text-2xl font-semibold leading-none tabular-nums">{total}</b>
          <span className="mt-1 text-xs text-muted-foreground">{t("전체 Run")}</span>
        </div>
      </div>
      <ul className="m-0 flex min-w-0 flex-1 list-none flex-col justify-center gap-1 p-0 text-sm">
        {OUTCOME_SPECS.map((spec) => {
          const share = total ? counts[spec.key] / total : 0;
          return (
            <li key={spec.key}>
              <button
                type="button"
                title={t("Run 목록에서 보기")}
                onClick={() => onSelect?.(spec.key)}
                className="flex w-full flex-col gap-1 rounded-md border-0 bg-transparent px-2 py-1 text-left shadow-none transition-colors duration-150 hover:bg-accent/60"
              >
                <span className="flex items-center gap-2">
                  <i className={cn("size-2.5 shrink-0 rounded-full", OUTCOME_COLORS[spec.key])} />
                  <span className="min-w-0 truncate text-muted-foreground">{labels[spec.key]}</span>
                  <b className="ml-auto font-semibold tabular-nums">{counts[spec.key]}</b>
                  <span className="w-9 shrink-0 text-right text-xs tabular-nums text-muted-foreground">{percent(counts[spec.key], total)}</span>
                </span>
                <span className="block h-1 overflow-hidden rounded-full bg-secondary">
                  <span className={cn("block h-full rounded-full", OUTCOME_COLORS[spec.key])} style={{ width: `${share * 100}%` }} />
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
