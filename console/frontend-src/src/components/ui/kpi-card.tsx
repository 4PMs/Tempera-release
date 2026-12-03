// The KPI card every screen that shows figures uses (shadcn-admin's dashboard card): the label and its icon on one row, the value under
// it, one muted detail line at the bottom. Cards in a row are the same height whatever they hold.
import { TrendingDown, TrendingUp } from "@/components/ui/icons";
import { LucideIcon } from "@/components/ui/icons";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Card } from "@/components/ui/kit";

/** How a figure moved since the week before: an arrow and the amount. It is red only where more is worse (rules broken). */
export type Change = { text: string; direction: "up" | "down"; worse?: boolean };

export function KpiCard({ label, icon: Icon, value, suffix, tone, detail, change, children }: { label: string; icon?: LucideIcon; value: string; suffix?: string; tone?: "problem"; detail?: React.ReactNode; change?: Change | null; children?: React.ReactNode }) {
  const Arrow = change?.direction === "down" ? TrendingDown : TrendingUp;
  return (
    <Card style={{ width: "100%", maxWidth: "none", height: "100%" }}>
      <Card.Body>
        <div className="flex min-h-[104px] flex-col gap-1.5 py-1">
          <div className="flex items-center justify-between gap-2">
            <span className="text-sm font-medium">{label}</span>
            {Icon && <Icon className={cn("size-4 shrink-0 text-muted-foreground", tone === "problem" && "text-destructive")} aria-hidden />}
          </div>
          <div className={cn("text-2xl font-semibold tabular-nums leading-8", tone === "problem" && "text-destructive")}>
            {value}
            {suffix && <span className="ml-1.5 text-sm font-normal text-muted-foreground">{suffix}</span>}
          </div>
          {(detail || change) && (
            <p className="m-0 flex items-center gap-2 text-xs tabular-nums text-muted-foreground">
              {detail && <span>{detail}</span>}
              {change && <span className={cn("inline-flex items-center gap-0.5", change.worse && "text-destructive")} title={t("지난 7일, 그 전 7일과 비교")}><Arrow className="size-3.5" aria-hidden />{change.text}</span>}
            </p>
          )}
          {children}
        </div>
      </Card.Body>
    </Card>
  );
}
