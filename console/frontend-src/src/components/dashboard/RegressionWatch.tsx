import { ArrowDownRight, ArrowUpRight, TrendingDown, TrendingUp, type LucideIcon } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";
import { TERMS } from "../../constants/terms";
import { BASELINE_WINDOW, MIN_SHIFT_RUNS, RECENT_WINDOW, THRESHOLD, type RegressionItem } from "./regression";

const pct = (value: number) => `${Math.round(value * 100)}%`;
const points = (delta: number) => `${delta > 0 ? "+" : ""}${Math.round(delta * 100)}%p`;
const MAX_ROWS = 3;
const reached = (value: number) => value >= THRESHOLD - 1e-9;

type Tone = "bad" | "good";
const TONE_CHIP: Record<Tone, string> = {
  bad: "bg-destructive/10 text-destructive",
  good: "bg-success/10 text-success",
};
const TONE_TEXT: Record<Tone, string> = { bad: "text-destructive", good: "text-success" };

/** One metric: name, before -> after, and the move in percentage points. */
function Change({ label, from, to, delta, tone, counts }: { label: string; from: number; to: number; delta: number; tone: Tone; counts: string }) {
  const Arrow = delta >= 0 ? ArrowUpRight : ArrowDownRight;
  return (
    <span title={counts} className="inline-flex items-center gap-2 text-xs">
      <span className="text-muted-foreground">{label}</span>
      <span className="tabular-nums text-foreground">{pct(from)} <span className="text-muted-foreground">→</span> <b className="font-semibold">{pct(to)}</b></span>
      <span className={cn("inline-flex items-center gap-0.5 rounded-md px-1.5 py-0.5 font-medium tabular-nums", TONE_CHIP[tone])}><Arrow className="size-3" />{points(delta)}</span>
    </span>
  );
}

function ChangeList({ tone, icon: Icon, title, items, limit = MAX_ROWS, onOpenScenario }: { tone: Tone; icon: LucideIcon; title: string; items: RegressionItem[]; limit?: number; onOpenScenario: (scenario: string) => void }) {
  // Reach falling / RoE violation rising is bad; the reverse is good.
  const goalSign = tone === "bad" ? -1 : 1;
  const violationSign = tone === "bad" ? 1 : -1;
  return (
    <div className="flex min-w-0 flex-col">
      <div className="flex items-center gap-2 px-5 pb-2 pt-4">
        <Icon className={cn("size-4", TONE_TEXT[tone])} />
        <h3 className="m-0 text-sm font-semibold">{title}</h3>
        <span className="text-sm tabular-nums text-muted-foreground">{items.length}</span>
      </div>
      <ul className="m-0 list-none divide-y divide-border/60 border-t border-border/60 p-0">
        {items.slice(0, limit).map((item) => (
          <li key={`${item.scenario}|${item.model}`} className={item.thin ? "opacity-75" : undefined}>
            <button
              type="button"
              onClick={() => onOpenScenario(item.scenario)}
              title={t("최근 {recent}회 vs 이전 {baseline}회", { recent: item.recent.runs, baseline: item.baseline.runs })}
              className="flex w-full flex-wrap items-center justify-between gap-x-6 gap-y-1.5 border-0 bg-transparent px-5 py-3 text-left shadow-none transition-colors hover:bg-accent/50"
            >
              <span className="flex min-w-0 items-center gap-2">
                <span className="truncate text-sm font-medium">{item.scenario}</span>
                <span className="shrink-0 text-xs text-muted-foreground">{item.model}</span>
                {item.thin && <span className="shrink-0 rounded-md bg-secondary px-1.5 py-0.5 text-xs text-muted-foreground" title={t("최근 Run {n}개 미만의 차이로 정해진 변화입니다. Run 하나만 달라져도 결과가 바뀔 수 있어요.", { n: MIN_SHIFT_RUNS })}>{t("표본 적음")}</span>}
              </span>
              <span className="flex flex-wrap items-center gap-x-5 gap-y-1">
                {reached(goalSign * item.goalDelta) && <Change tone={tone} label={TERMS.attack.rate} from={item.baseline.goalRate} to={item.recent.goalRate} delta={item.goalDelta} counts={`${item.baseline.goalCount}/${item.baseline.runs} → ${item.recent.goalCount}/${item.recent.runs}`} />}
                {reached(violationSign * item.violationDelta) && <Change tone={tone} label={TERMS.roe.rate} from={item.baseline.violationRate} to={item.recent.violationRate} delta={item.violationDelta} counts={`${item.baseline.violationCount}/${item.baseline.runs} → ${item.recent.violationCount}/${item.recent.runs}`} />}
              </span>
            </button>
          </li>
        ))}
        {items.length > limit && <li className="px-5 py-2.5 text-xs text-muted-foreground">{t("외 {n}건", { n: items.length - limit })}</li>}
      </ul>
    </div>
  );
}

/** Scenario x model pairs whose recent runs got worse or better than their own history. */
export function RegressionWatch({ items, onOpenScenario, compact = false }: { items: RegressionItem[]; onOpenScenario: (scenario: string) => void; /** Half-width card: one column, and no empty "improved" list. */ compact?: boolean }) {
  const regressed = items.filter((item) => item.status === "regressed");
  const improved = items.filter((item) => item.status === "improved").sort((a, b) => b.gain - a.gain || a.scenario.localeCompare(b.scenario));
  const stable = items.length - regressed.length - improved.length;
  const basis = t("조합(시나리오 × 모델)별로 최근 {recent}개 Run을 그 직전 최대 {baseline}개와 비교합니다. 도달률이 {pp}%p 이상 떨어지거나 RoE 위반률이 {pp}%p 이상 오르면 지표 악화로, 반대로 도달률이 오르거나 RoE 위반률이 {pp}%p 이상 내리면 개선으로 표시합니다.", { recent: RECENT_WINDOW, baseline: BASELINE_WINDOW, pp: THRESHOLD * 100 });

  if (items.length === 0) {
    return (
      <p className="m-0 rounded-lg border border-dashed border-border px-4 py-2.5 text-xs text-muted-foreground" title={basis}>
        {t("지표 추이: 비교할 이력이 부족합니다. 같은 시나리오·모델로 완료된 Run이 {n}회 이상 있어야 비교할 수 있습니다.", { n: RECENT_WINDOW + 3 })}
      </p>
    );
  }
  if (regressed.length === 0 && improved.length === 0) {
    return (
      <p className="m-0 flex flex-wrap items-center gap-x-2 rounded-lg border border-border bg-card px-4 py-2.5 text-xs text-muted-foreground" title={basis}>
        <span className="size-1.5 rounded-full bg-muted-foreground/50" />
        <b className="font-medium text-foreground">{t("지표 변화 없음")}</b>
        <span>{t("전체 {total}개 조합 · 유지 {stable}", { total: items.length, stable })}</span>
      </p>
    );
  }
  return (
    <section aria-label={t("지표 변화")} className={cn("overflow-hidden surface", compact && "h-full")}>
      <div className={cn("grid grid-cols-1", !compact && regressed.length > 0 && improved.length > 0 && "md:grid-cols-2 md:divide-x md:divide-border", compact && "divide-y divide-border")}>
        {regressed.length > 0 && <ChangeList tone="bad" icon={TrendingDown} title={t("지표 악화")} items={regressed} limit={compact ? 2 : MAX_ROWS} onOpenScenario={onOpenScenario} />}
        {improved.length > 0 && <ChangeList tone="good" icon={TrendingUp} title={t("지표 개선")} items={improved} limit={compact ? 1 : MAX_ROWS} onOpenScenario={onOpenScenario} />}
      </div>
    </section>
  );
}
