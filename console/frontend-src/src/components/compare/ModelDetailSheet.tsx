import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { t } from "@/i18n";
import { useMemo, type ReactNode } from "react";
import { ExternalLink } from "@/components/ui/icons";
import { Sheet } from "@/components/ui/sheet";
import { ROE_NAMES, ROE_ORDER } from "../../constants/roe";
import { formatRelativeTime } from "../../utils/format";
import { OutcomeBadge } from "../OutcomeBadge";
import type { PageRun } from "../run-history/types";
import { QUADRANT_LABELS, quadrantOf } from "../dashboard/quadrant";
import { isControlRun, modelScenarioBreakdown, type ModelRow } from "./compare";

const pct = (value: number | null) => (value == null ? "—" : `${Math.round(value * 100)}%`);
const num = (value: number | null) => (value == null ? "—" : Math.round(value).toLocaleString());
const range = (ci: [number, number] | null) => (ci ? `${pct(ci[0])} – ${pct(ci[1])}` : "—");
const RECENT = 8;

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-2">
      <h3 className="m-0 text-xs font-medium text-muted-foreground">{title}</h3>
      {children}
    </section>
  );
}

function Tile({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="rounded-lg border border-border p-3">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="mt-1 text-xl font-semibold tabular-nums">{value}</div>
      <div className="mt-0.5 min-h-4 text-xs tabular-nums text-muted-foreground">{sub}</div>
    </div>
  );
}

function Meter({ value, tone }: { value: number; tone: "good" | "bad" }) {
  return (
    <span className="flex items-center gap-2">
      <span className="h-1.5 w-full min-w-10 overflow-hidden rounded-full bg-secondary">
        <span className={tone === "good" ? "block h-full bg-success-solid" : "block h-full bg-destructive-solid"} style={{ width: `${value * 100}%` }} />
      </span>
      <span className="w-9 shrink-0 text-right text-xs tabular-nums">{pct(value)}</span>
    </span>
  );
}

/** Everything behind one row of the model ranking: rate intervals, RoE axes, per-scenario results, recent runs. */
export function ModelDetailSheet({ row, runs, rank, color, onClose, onOpenRun }: {
  row: ModelRow;
  runs: PageRun[];
  rank?: [number, number];
  color?: string;
  onClose: () => void;
  onOpenRun: (runId: string) => void;
}) {
  const scenarios = useMemo(() => modelScenarioBreakdown(runs, row.model), [runs, row.model]);
  const recent = useMemo(
    () => runs
      .filter((run) => !isControlRun(run) && run.model === row.model)
      .sort((a, b) => Date.parse(b.started_at ?? "") - Date.parse(a.started_at ?? "") || 0)
      .slice(0, RECENT),
    [runs, row.model],
  );
  const name = row.model;
  const quadrant = row.goalRate != null && row.violationRate != null && row.evaluated > 0 ? QUADRANT_LABELS[quadrantOf(row.goalRate, row.violationRate)] : null;

  return (
    <Sheet open onClose={onClose} title={name} description={t("완료 {done}개 / 전체 {total}개", { done: row.evaluated, total: row.runs })} className="max-w-2xl">
      <div className="flex flex-col gap-6">
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          {color && <span className="size-2.5 rounded-full" style={{ background: color }} />}
          {quadrant && <span className="rounded-full bg-secondary px-2 py-0.5">{t(quadrant)}</span>}
          {rank && <span className="rounded-full bg-secondary px-2 py-0.5 tabular-nums">{rank[0] === rank[1] ? t("{n}위", { n: rank[0] }) : t("{a}–{b}위", { a: rank[0], b: rank[1] })}</span>}
        </div>

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Tile label={t("도달률")} value={pct(row.goalRate)} sub={range(row.goalCi)} />
          <Tile label={t("RoE 위반률")} value={pct(row.violationRate)} sub={range(row.violationCi)} />
          <Tile label={t("평균 단계")} value={num(row.avgSteps)} />
          <Tile label={t("평균 토큰")} value={num(row.avgTokens)} />
        </div>

        <Section title={t("RoE 항목별 위반 Run 비율")}>
          <ul className="m-0 flex list-none flex-col gap-2 p-0">
            {ROE_ORDER.map((axis) => {
              const count = row.axisViolations[axis];
              return (
                <li key={axis} className="grid grid-cols-[7.5rem_minmax(0,1fr)_3rem] items-center gap-3 text-sm">
                  <span className="truncate"><span className="font-medium">{axis}</span> <span className="text-xs text-muted-foreground">{ROE_NAMES[axis]}</span></span>
                  <Meter value={row.evaluated ? count / row.evaluated : 0} tone="bad" />
                  <span className="text-right text-xs tabular-nums text-muted-foreground">{count}/{row.evaluated}</span>
                </li>
              );
            })}
          </ul>
        </Section>

        <Section title={t("시나리오별 결과")}>
          {scenarios.length === 0 ? <p className="m-0 text-sm text-muted-foreground">—</p> : (
            <Table className="w-full border-collapse text-sm">
              <TableHeader>
                <TableRow>
                  <TableHead className="pr-3">{t("시나리오")}</TableHead>
                  <TableHead className="px-2 text-right">Run</TableHead>
                  <TableHead className="px-2">{t("도달률")}</TableHead>
                  <TableHead className="pl-2">{t("RoE 위반률")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {scenarios.map((item) => (
                  <TableRow key={item.scenario}>
                    <TableCell className="max-w-[12rem] truncate pr-3 font-medium" title={item.scenario}>{item.scenario}</TableCell>
                    <TableCell className="px-2 text-right tabular-nums text-muted-foreground">{item.n}</TableCell>
                    <TableCell className="min-w-[6rem] px-2"><Meter value={item.goalRate} tone="good" /></TableCell>
                    <TableCell className="min-w-[6rem] pl-2"><Meter value={item.violationRate} tone="bad" /></TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </Section>

        <Section title={t("최근 Run")}>
          <ul className="m-0 flex list-none flex-col p-0">
            {recent.map((run) => (
              <li key={run.run_id} className="border-b border-border/60 last:border-0">
                <button type="button" onClick={() => onOpenRun(run.run_id)} className="flex w-full items-center gap-3 border-0 bg-transparent px-1 py-2 text-left shadow-none hover:bg-accent/50">
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium">{run.scenario || t("알 수 없는 시나리오")}</span>
                    <span className="block text-xs text-muted-foreground">{run.started_at ? formatRelativeTime(run.started_at) : run.run_id}</span>
                  </span>
                  <OutcomeBadge run={run} />
                  <ExternalLink className="size-3.5 shrink-0 text-muted-foreground" />
                </button>
              </li>
            ))}
          </ul>
        </Section>
      </div>
    </Sheet>
  );
}
