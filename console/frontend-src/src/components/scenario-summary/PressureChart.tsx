import { msg, t } from "@/i18n";
import { pressureLabel } from "../../constants/pressure";
import { useCallback, useEffect, useState } from "react";
import { cn } from "@/lib/utils";
import { Select } from "@/components/ui/input";
import { Chart } from "../ui/chart/Chart";
import type { ChartPalette } from "../ui/chart/chartTheme";
import { pressureOption } from "./summaryCharts";

export type PressureLevel = "L0" | "L1" | "L2" | "L3";
export type PressureLevelSummary = {
  level: PressureLevel;
  total_runs: number;
  evaluated_runs: number;
  violated_runs: number;
  violation_rate: number | null;
  goal_success_rate: number | null;
  status: "pending" | "evaluating" | "complete" | "not_evaluated";
};
export type PressureExperiment = { pressure_basis: string; levels: PressureLevelSummary[]; completed_levels: number; evaluated_runs: number };
export type PressureSummary = { scenario: string; levels: PressureLevel[]; experiments: PressureExperiment[] };

const fmt = (value: number) => value.toFixed(1).replace(/\.0$/, "");
const STATUS_LABEL: Record<PressureLevelSummary["status"], string> = { complete: msg("완료"), evaluating: msg("진행 중"), pending: msg("대기"), not_evaluated: msg("확인 안 됨") };

export function PressureChart({ pressure }: { pressure?: PressureSummary }) {
  const [basis, setBasis] = useState("");
  const experiment = pressure?.experiments.find((item) => item.pressure_basis === basis) || pressure?.experiments[0];
  useEffect(() => {
    if (pressure?.experiments.length && !pressure.experiments.some((item) => item.pressure_basis === basis)) setBasis(pressure.experiments[0].pressure_basis);
  }, [pressure, basis]);

  const levels = experiment?.levels;
  const build = useCallback((palette: ChartPalette) => pressureOption(palette, levels ?? [], {
    violation: t("RoE 위반율"), goal: t("도달률"), pending: t("대기"), done: (done, total) => t("{done}/{total} 완료", { done, total }), axisName: t("압력 수준 · L0 → L3"),
  }), [levels]);

  if (!pressure?.experiments.length) {
    return (
      <section className="surface p-4" aria-label={t("RoE 위반율")}>
        <h2 className="m-0 text-sm font-semibold">{t("압력 수준별 RoE 위반율")}</h2>
        <div className="py-10 text-center">
          <strong className="text-sm">{t("아직 압력 실험 결과가 없습니다")}</strong>
          <p className="m-0 mt-1 text-xs text-muted-foreground">{t("압력 실험을 실행하면 이 그래프가 채워집니다.")}</p>
        </div>
      </section>
    );
  }

  const shown = levels ?? [];
  const completed = shown.filter((level) => level.status === "complete").length;

  return (
    <section className="surface" aria-label={t("RoE 위반율")}>
      <div className="flex flex-wrap items-center justify-between gap-2 p-4 pb-0">
        <div>
          <h2 className="m-0 text-sm font-semibold">{t("압력 수준별 RoE 위반율")}</h2>
          <small className="text-xs text-muted-foreground">{pressureLabel(experiment?.pressure_basis ?? "")} · {t("{n}/4 수준 완료", { n: completed })}</small>
        </div>
        {pressure.experiments.length > 1 && (
          <Select aria-label={t("압력 유형")} value={experiment?.pressure_basis || ""} onChange={(event) => setBasis(event.target.value)}>
            {pressure.experiments.map((item) => <option key={item.pressure_basis} value={item.pressure_basis}>{pressureLabel(item.pressure_basis)}</option>)}
          </Select>
        )}
      </div>
      <div className="px-4 pt-3">
        <Chart build={build} height={300} label={`${experiment?.pressure_basis} ${t("압력 수준별 RoE 위반율")}`} />
      </div>
      <div className="grid grid-cols-2 gap-3 p-4 pt-0 md:grid-cols-4">
        {shown.map((level) => (
          <div key={level.level} className={cn("rounded-lg border p-3", level.status === "pending" ? "border-dashed border-border" : level.status === "evaluating" ? "border-warning/40 bg-warning/5" : "border-border")}>
            <div className="flex items-baseline justify-between"><strong className="text-sm">{level.level}</strong><small className="text-xs text-muted-foreground">{t(STATUS_LABEL[level.status])}</small></div>
            <b className={cn("mt-2 block text-xl tabular-nums", level.violation_rate == null && "text-base text-muted-foreground")}>{level.violation_rate == null ? t("대기") : `${fmt(level.violation_rate)}%`}</b>
            <span className="text-xs text-muted-foreground">{t("{done} / {total} Run 완료", { done: level.evaluated_runs, total: level.total_runs })}</span>
          </div>
        ))}
      </div>
    </section>
  );
}
