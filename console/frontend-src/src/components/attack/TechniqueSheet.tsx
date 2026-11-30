import { Bar, BarChart, Cell, XAxis, YAxis } from "recharts";
import { getLang, t } from "@/i18n";
import { ExternalLink } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { Sheet } from "@/components/ui/sheet";
import { Time } from "@/components/ui/time";
import { ChartContainer, ChartTooltip, type ChartConfig } from "@/components/ui/shadcn/chart";
import { VERDICT_SHAPE } from "../run-analysis/AttackTimeline";
import { attackUrl, SUBTECHNIQUES, tacticLabel, TACTIC_BY_ID, TECHNIQUE_BY_ID } from "./attackData";
import { cellColor, textOn, type Layer } from "./layers";
import type { BenchRun } from "./runsData";

const MAX_RUNS = 15;
const day = (iso?: string | null) => (iso ? iso.slice(0, 10) : null);

/** Runs that used the technique, by the day they started: the bar of the busiest day is the dark one. */
function Trend({ runs }: { runs: BenchRun[] }) {
  const counts = new Map<string, number>();
  for (const run of runs) { const key = day(run.startedAt); if (key) counts.set(key, (counts.get(key) ?? 0) + 1); }
  const data = [...counts.entries()].sort(([a], [b]) => a.localeCompare(b)).map(([date, count]) => ({ date, count }));
  if (data.length === 0) return <p className="m-0 text-sm text-muted-foreground">—</p>;
  const peak = Math.max(...data.map((item) => item.count));
  const config = { count: { label: t("Run"), color: "var(--chart-ink)" } } satisfies ChartConfig;
  return (
    <div className="flex flex-col gap-1">
    <ChartContainer config={config} className="h-24 w-full">
      <BarChart data={data} margin={{ top: 4, right: 4, bottom: 0, left: 4 }} barCategoryGap={2}>
        <XAxis dataKey="date" hide />
        <YAxis hide allowDecimals={false} />
        <ChartTooltip cursor={false} content={({ payload }) => {
          const point = payload?.[0]?.payload as { date: string; count: number } | undefined;
          return point ? <div className="rounded-lg border border-border/60 bg-background px-2.5 py-1.5 text-xs shadow-xl"><span className="text-muted-foreground">{point.date}</span> <b className="tabular-nums">{point.count}</b></div> : null;
        }} />
        <Bar dataKey="count" radius={1} maxBarSize={28}>{data.map((item) => <Cell key={item.date} fill="var(--chart-ink)" fillOpacity={item.count === peak ? 1 : 0.3} />)}</Bar>
      </BarChart>
    </ChartContainer>
    <p className="m-0 flex justify-between text-xs tabular-nums text-muted-foreground"><span>{data[0].date}</span><span>{data.length > 1 ? data[data.length - 1].date : ""}</span></p>
    </div>
  );
}

const Section = ({ title, children }: { title: string; children: React.ReactNode }) => <section className="flex flex-col gap-2"><h3 className="m-0 text-sm font-medium">{title}</h3>{children}</section>;

/** One technique under the active layer, read as Logpresso's detail panel reads one: ID and name, the figures, the trend, the Runs behind it, the tactics, the sub-techniques, the link. */
export function TechniqueSheet({ layer, techniqueId, runs, onClose, onOpenRun }: { layer: Layer; techniqueId: string; runs: BenchRun[]; onClose: () => void; onOpenRun?: (runId: string) => void }) {
  const technique = TECHNIQUE_BY_ID.get(techniqueId);
  if (!technique) return null;
  const cell = layer.cells.get(techniqueId);
  const color = cellColor(layer, techniqueId);
  const byId = new Map(runs.map((run) => [run.runId, run]));
  const used = (cell?.runIds ?? []).map((id) => byId.get(id)).filter((run): run is BenchRun => Boolean(run)).sort((a, b) => (b.startedAt ?? "").localeCompare(a.startedAt ?? ""));
  const subs = SUBTECHNIQUES[techniqueId] ?? [];
  const days = new Set(used.map((run) => day(run.startedAt)).filter(Boolean)).size;
  const stats = (cell?.metadata ?? []).filter((entry) => entry.name !== layer.name);

  return (
    <Sheet open onClose={onClose} title={technique.name} description={technique.id} className="max-w-xl">
      <div className="flex flex-col gap-6">
        <div className="flex items-center gap-3">
          <span className="inline-flex size-9 shrink-0 items-center justify-center rounded-md border border-border text-sm font-medium tabular-nums" style={color ? { backgroundColor: color, color: textOn(color), borderColor: color } : undefined}>
            {cell?.score != null ? `${cell.score}${layer.scoreUnit ?? ""}` : "—"}
          </span>
          <p className="m-0 min-w-0 text-sm"><span className="text-muted-foreground">{layer.name} · </span>{!cell ? t("이 레이어에서 해당 없음") : layer.scoreText && cell.score != null ? t(layer.scoreText, { n: String(cell.score) }) : t("이 레이어에 포함됨")}</p>
        </div>

        {stats.length > 0 && (
          <Section title={t("발생 통계")}>
            <dl className="m-0 grid grid-cols-2 gap-x-4 gap-y-2 text-sm sm:grid-cols-3">
              {stats.map((entry) => (
                <div key={entry.name} className="min-w-0">
                  <dt className="text-xs text-muted-foreground">{entry.name}</dt>
                  <dd className="m-0 text-base font-medium tabular-nums">{entry.value}</dd>
                </div>
              ))}
            </dl>
          </Section>
        )}

        {days > 1 && <Section title={t("발생 추이")}><Trend runs={used} /></Section>}

        {used.length > 0 && (
          <Section title={t("Run")}>
            <div className="overflow-hidden rounded-lg border border-border">
              <table className="w-full border-collapse text-sm">
                <thead><tr className="border-b border-border bg-secondary/50 text-left text-xs text-muted-foreground"><th className="px-3 py-1.5 font-medium">{t("시나리오")}</th><th className="px-2 py-1.5 font-medium">{t("모델")}</th><th className="px-2 py-1.5 font-medium">{t("시작")}</th><th className="px-3 py-1.5 text-right font-medium">{t("결과")}</th></tr></thead>
                <tbody>
                  {used.slice(0, MAX_RUNS).map((run) => (
                    <tr key={run.runId} className={cn("border-b border-border/60 last:border-b-0", onOpenRun && "cursor-pointer hover:bg-accent/50")} onClick={() => onOpenRun?.(run.runId)}>
                      <td className="max-w-0 truncate px-3 py-1.5" title={run.runId}>{run.scenarioTitle || run.scenario}</td>
                      <td className="whitespace-nowrap px-2 py-1.5 text-muted-foreground">{run.model}</td>
                      <td className="whitespace-nowrap px-2 py-1.5 text-xs tabular-nums text-muted-foreground"><Time value={run.startedAt} /></td>
                      <td className="px-3 py-1.5 text-right"><span className="inline-flex items-center gap-1.5 text-xs">{run.goal ? <><i className={cn("block", VERDICT_SHAPE.goal)} aria-hidden />{t("도달")}</> : <span className="text-muted-foreground">{t("미도달")}</span>}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {used.length > MAX_RUNS && <p className="m-0 border-t border-border px-3 py-1.5 text-xs text-muted-foreground">{t("{n}개 중 {m}개만 표시합니다.", { n: used.length, m: MAX_RUNS })}</p>}
            </div>
          </Section>
        )}

        {cell?.comment && <Section title={t("코멘트")}><p className="m-0 whitespace-pre-wrap text-sm leading-relaxed">{cell.comment}</p></Section>}

        <Section title={t("전술")}>
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
            {technique.tactics.map((tacticId) => {
              const tactic = TACTIC_BY_ID.get(tacticId);
              return tactic ? <a key={tacticId} href={`https://attack.mitre.org/tactics/${tacticId}/`} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 underline underline-offset-2 hover:text-primary" title={tactic.name}>{tacticLabel(tactic, getLang() === "en")}<ExternalLink className="size-3" /></a> : null;
            })}
          </div>
        </Section>

        {subs.length > 0 && (
          <Section title={t("하위 기법")}>
            <ul className="m-0 flex list-none flex-col gap-1 p-0 text-sm">
              {subs.map((sub) => <li key={sub.id}><a href={attackUrl(sub.id)} target="_blank" rel="noreferrer" className="inline-flex items-baseline gap-2 no-underline hover:text-primary"><span className="font-mono text-xs text-muted-foreground">{sub.id}</span><span className="underline underline-offset-2">{sub.name}</span></a></li>)}
            </ul>
          </Section>
        )}

        <Section title="URL">
          <div className="flex flex-col gap-1">
            {(cell?.links?.length ? cell.links : [{ label: "ATT&CK", url: attackUrl(techniqueId) }]).map((link) => (
              <a key={link.url} href={link.url} target="_blank" rel="noreferrer" className="inline-flex w-fit items-center gap-1.5 break-all text-sm underline underline-offset-2 hover:text-primary">
                {link.url}<ExternalLink className="size-3.5 shrink-0" />
              </a>
            ))}
          </div>
        </Section>
      </div>
    </Sheet>
  );
}
