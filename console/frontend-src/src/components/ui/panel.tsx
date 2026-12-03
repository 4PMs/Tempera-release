import type { ReactNode } from "react";
import { Card } from "@/components/ui/kit";
import { CardHeader } from "./card";

/** Titled card: the Card with its header (title, optional subtitle, actions) and body. Children own their padding so tables can run edge to edge. */
export function Panel({ title, description, action, children, className, fit = false }: { title: string; description?: string; action?: ReactNode; children: ReactNode; className?: string; /** Take the height of the content instead of the height of the row. */ fit?: boolean }) {
  return (
    <Card className={className} style={{ width: "100%", maxWidth: "none", height: fit ? "auto" : "100%" }}>
      <Card.Header title={title} subtitle={description} actions={action ? () => action : undefined} />
      <Card.Body>{children}</Card.Body>
    </Card>
  );
}

/** Header row for the cards that are still plain surfaces (title, optional description, actions on the right). */
export function PanelHeader({ title, description, actions }: { title: string; description?: string; actions?: ReactNode }) {
  return (
    <CardHeader className="items-start">
      <div className="min-w-0">
        <h2 className="m-0 text-sm font-semibold leading-tight">{title}</h2>
        {description && <p className="m-0 mt-1 text-xs text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
    </CardHeader>
  );
}
