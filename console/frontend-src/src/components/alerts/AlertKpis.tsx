import { useMemo } from "react";
import { t } from "@/i18n";
import { Badge, StatCard, type Tone } from "../overview/OverviewCards";
import { historyByDay, weekPair, type Point } from "../overview/trend";
import type { Alert } from "./alertFeed";

export type AlertKpiTarget = "new" | "critical" | "high" | "acknowledged";

const SPAN = 14;

/** What a card says about its series: the dates it spans, as the home's cards do, or that there is nothing in it. */
const rangeOf = (points: Point[]) => (points.length > 0 ? <><span>{t("최근 14일")}</span><span>{points[0].date.slice(5)} ~ {points[points.length - 1].date.slice(5)}</span></> : <span>—</span>);

/**
 * The four figures the alert page is opened for, drawn as the home draws its cards: the number, how it moved against the 7 days before, and the
 * last two weeks as a line. New alerts are counted by when they were raised; the acknowledged ones by when somebody acknowledged them, so the
 * line shows the work being done, not only the work arriving. Each card opens the list it counts.
 */
export function AlertKpis({ alerts, onOpen }: { alerts: Alert[]; onOpen: (target: AlertKpiTarget) => void }) {
  const cards = useMemo(() => {
    const fresh = alerts.filter((alert) => alert.status === "new");
    const acknowledged = alerts.filter((alert) => alert.status === "acknowledged");
    const series = (list: Alert[], time: (alert: Alert) => string | null | undefined) => historyByDay(list.map(time), SPAN);
    const raised = (alert: Alert) => alert.event.at;
    const make = (target: AlertKpiTarget, list: Alert[], points: Point[]) => ({ target, count: list.length, points, week: weekPair(points) });
    return [
      make("new", fresh, series(fresh, raised)),
      make("critical", fresh.filter((alert) => alert.severity === "critical"), series(fresh.filter((alert) => alert.severity === "critical"), raised)),
      make("high", fresh.filter((alert) => alert.severity === "high"), series(fresh.filter((alert) => alert.severity === "high"), raised)),
      make("acknowledged", acknowledged, series(acknowledged, (alert) => alert.updatedAt)),
    ];
  }, [alerts]);
  const look: Record<AlertKpiTarget, { label: string; tone: Tone; worse: "up" | null }> = {
    new: { label: t("신규 실행경고"), tone: "ink", worse: "up" },
    critical: { label: t("치명적 · 신규"), tone: "red", worse: "up" },
    high: { label: t("높음 · 신규"), tone: "ink", worse: "up" },
    acknowledged: { label: t("확인됨"), tone: "ink", worse: null },
  };
  return (
    <div data-dashboard-kpi-row className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
      {cards.map((card) => (
        <StatCard
          key={card.target}
          compact
          label={look[card.target].label}
          value={card.count}
          unit={t("건")}
          badge={card.points.length > 0 ? <Badge diff={card.week.last - card.week.before} worse={look[card.target].worse} /> : null}
          points={card.points}
          tone={look[card.target].tone}
          footer={rangeOf(card.points)}
          onOpen={() => onOpen(card.target)}
        />
      ))}
    </div>
  );
}
