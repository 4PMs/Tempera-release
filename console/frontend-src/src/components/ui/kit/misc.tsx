// Small display pieces: message, spinner, chip, tabs, paginator, breadcrumbs, progress, card, collapsible panel.
import * as React from "react";
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronLeft, ChevronRight, Info, Loader2, X, XCircle } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { Progress as BaseProgress } from "../shadcn/progress";
import { Button } from "./button";

const MESSAGE = {
  info: { icon: Info, tone: "text-foreground" },
  success: { icon: CheckCircle2, tone: "text-foreground" },
  warning: { icon: AlertTriangle, tone: "text-warning" },
  error: { icon: XCircle, tone: "text-destructive" },
} as const;

export function Message({ type = "info", children, onRequestRemove, className }: { type?: keyof typeof MESSAGE | string; children?: React.ReactNode; onRequestRemove?: () => void; className?: string }) {
  const meta = MESSAGE[type as keyof typeof MESSAGE] ?? MESSAGE.info;
  const Icon = meta.icon;
  return (
    <div role={type === "error" ? "alert" : "status"} className={cn("flex items-start gap-2.5 rounded-lg border border-border bg-card px-3.5 py-2.5 text-sm", className)}>
      <Icon className={cn("mt-0.5 size-4 shrink-0", meta.tone)} aria-hidden />
      <div className="min-w-0 flex-1">{children}</div>
      {onRequestRemove && <button type="button" aria-label="닫기" onClick={onRequestRemove} className="border-0 bg-transparent p-0 text-muted-foreground shadow-none hover:text-foreground"><X className="size-4" /></button>}
    </div>
  );
}

export function WaitSpinner({ size = "medium" }: { size?: "small" | "medium" | "large" | string }) {
  return <Loader2 role="status" aria-label="불러오는 중" className={cn("animate-spin text-muted-foreground", size === "small" ? "size-3.5" : size === "large" ? "size-7" : "size-5")} />;
}

export function Chip({ label, children, icon: Icon, onRequestRemove, className }: { label?: React.ReactNode; tone?: string; icon?: React.ComponentType<{ className?: string }>; onRequestRemove?: () => void; children?: React.ReactNode; className?: string }) {
  return (
    <span className={cn("inline-flex h-6 items-center gap-1 rounded-md border border-border bg-muted/40 px-2 text-xs font-medium", className)}>
      {Icon && <Icon className="size-3.5" />}
      {children ?? label}
      {onRequestRemove && <button type="button" aria-label="제거" onClick={onRequestRemove} className="ml-0.5 border-0 bg-transparent p-0 text-muted-foreground shadow-none hover:text-foreground"><X className="size-3" /></button>}
    </span>
  );
}

type TabBarProps = { activeTabId?: string; onChange?: (event: unknown, data: { selectedTabId: string }) => void; children?: React.ReactNode; className?: string };
type TabProps = { tabId: string; label?: React.ReactNode; disabled?: boolean; children?: React.ReactNode };

/** A bar of tabs; the active one has an underline in the accent. */
export function TabBar({ activeTabId, onChange, children, className }: TabBarProps) {
  const tabs = React.Children.toArray(children).filter(React.isValidElement) as React.ReactElement<TabProps>[];
  return (
    <div role="tablist" className={cn("flex items-center gap-1 overflow-x-auto overscroll-x-contain border-b border-border", className)}>
      {tabs.map((tab) => {
        const { tabId, label, disabled } = tab.props;
        const active = tabId === activeTabId;
        return (
          <button key={tabId} type="button" role="tab" aria-selected={active} disabled={disabled} onClick={() => onChange?.({}, { selectedTabId: tabId })} className={cn("-mb-px whitespace-nowrap border-0 border-b-2 border-transparent bg-transparent px-3 py-2 text-sm font-medium shadow-none outline-none transition-colors focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring disabled:pointer-events-none disabled:opacity-50", active ? "!border-primary text-foreground" : "text-muted-foreground hover:text-foreground")}>{label ?? tab.props.children}</button>
        );
      })}
    </div>
  );
}
TabBar.Tab = function Tab(_props: TabProps) { return null; };

export function Paginator({ current = 1, totalPages = 1, onChange }: { current?: number; totalPages?: number; onChange?: (event: unknown, data: { page: number }) => void }) {
  const go = (page: number) => onChange?.({}, { page });
  return (
    <nav aria-label="페이지" className="inline-flex items-center gap-1">
      <Button appearance="subtle" aria-label="이전 페이지" disabled={current <= 1} onClick={() => go(current - 1)} icon={<ChevronLeft />} />
      <span className="px-2 text-sm tabular-nums">{current} / {totalPages}</span>
      <Button appearance="subtle" aria-label="다음 페이지" disabled={current >= totalPages} onClick={() => go(current + 1)} icon={<ChevronRight />} />
    </nav>
  );
}

export function Breadcrumbs({ children, onClick }: { children?: React.ReactNode; onClick?: (event: React.MouseEvent, data: { to: string }) => void }) {
  const items = React.Children.toArray(children).filter(React.isValidElement) as React.ReactElement<{ label?: React.ReactNode; to?: string; onClick?: (event: React.MouseEvent) => void }>[];
  return (
    <nav aria-label="경로" className="flex items-center gap-1 text-sm">
      {items.map((item, index) => {
        const last = index === items.length - 1;
        return (
          <React.Fragment key={index}>
            {last ? <span aria-current="page" className="font-medium">{item.props.label}</span> : <a href={item.props.to} onClick={(event) => (item.props.onClick ?? ((e: React.MouseEvent) => onClick?.(e, { to: item.props.to ?? "" })))(event)} className="text-muted-foreground no-underline hover:text-foreground">{item.props.label}</a>}
            {!last && <ChevronRight className="size-3.5 text-muted-foreground" aria-hidden />}
          </React.Fragment>
        );
      })}
    </nav>
  );
}
Breadcrumbs.Item = function Item(_props: { label?: React.ReactNode; to?: string; onClick?: (event: React.MouseEvent) => void }) { return null; };

export function Progress({ percentage, value, className, "aria-label": ariaLabel }: { percentage?: number; value?: number; className?: string; "aria-label"?: string }) {
  return <BaseProgress value={percentage ?? value ?? 0} className={className} aria-label={ariaLabel} />;
}

export function Heading({ level = 2, children, style }: { level?: number; children?: React.ReactNode; style?: React.CSSProperties }) {
  const Tag = `h${Math.min(Math.max(level, 1), 6)}` as "h2";
  return <Tag style={style} className="m-0 text-base font-semibold">{children}</Tag>;
}

type CardProps = { className?: string; style?: React.CSSProperties; children?: React.ReactNode; role?: string; "aria-label"?: string };

/** shadcn Card: rounded, hairline border, no shadow. Header = title + subtitle + actions; Body carries the padding. */
export function Card({ className, style, children, ...props }: CardProps) {
  return <div className={cn("flex flex-col overflow-hidden rounded-lg border border-border bg-card text-card-foreground", className)} style={style} {...props}>{children}</div>;
}
Card.Header = function CardHeader({ title, subtitle, icon, actions }: { title?: React.ReactNode; subtitle?: React.ReactNode; icon?: React.ReactNode; actions?: () => React.ReactNode }) {
  return (
    <div className={cn("flex justify-between gap-3 px-4 pt-4", subtitle ? "items-start" : "min-h-12 items-center")}>
      <div className="flex min-w-0 items-center gap-2">
        {icon}
        <div className="min-w-0">
          <h3 className="m-0 text-sm font-semibold leading-5">{title}</h3>
          {subtitle && <p className="m-0 mt-0.5 text-xs text-muted-foreground">{subtitle}</p>}
        </div>
      </div>
      {actions && <div className="flex shrink-0 items-center gap-2">{actions()}</div>}
    </div>
  );
};
Card.Body = function CardBody({ className, ...props }: React.ComponentProps<"div">) {
  return <div className={cn("min-h-0 flex-1 p-4", className)} {...props} />;
};

export function CollapsiblePanel({ title, children, defaultOpen = false }: { title?: React.ReactNode; children?: React.ReactNode; defaultOpen?: boolean }) {
  return (
    <details open={defaultOpen} className="group rounded-lg border border-border">
      <summary className="flex cursor-pointer list-none items-center justify-between px-3 py-2 text-sm font-medium"><span>{title}</span><ChevronDown className="size-4 transition-transform group-open:rotate-180" aria-hidden /></summary>
      <div className="border-t border-border p-3">{children}</div>
    </details>
  );
}
