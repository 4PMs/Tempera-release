import { useState } from "react";
import { ChevronRight } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { ActionButton } from "./packetUi";
import { isSensitiveKey } from "./sessionModel";

const VALUE = {
  string: "text-success",
  number: "text-info",
  other: "text-primary",
} as const;

const isContainer = (value: unknown): value is Record<string, unknown> | unknown[] => value !== null && typeof value === "object";
const entriesOf = (value: Record<string, unknown> | unknown[]): [string, unknown][] => (Array.isArray(value) ? value.map((item, index) => [String(index), item]) : Object.entries(value));

function Primitive({ value }: { value: unknown }) {
  if (typeof value === "string") return <span className={cn("break-all", VALUE.string)}>"{value}"</span>;
  if (typeof value === "number") return <span className={VALUE.number}>{String(value)}</span>;
  return <span className={VALUE.other}>{String(value)}</span>;
}

function summary(value: Record<string, unknown> | unknown[]) {
  if (Array.isArray(value)) return `Array(${value.length})`;
  const keys = Object.keys(value);
  return `{${keys.slice(0, 3).join(", ")}${keys.length > 3 ? ", …" : ""}}`;
}

function Node({ name, value, level, depth, last }: { name?: string; value: unknown; level: number; depth: number; last: boolean }) {
  const [open, setOpen] = useState(level < depth);
  const sensitive = name != null && isSensitiveKey(name) && !isContainer(value);
  const label = name != null && <><span className="text-foreground/90">{Number.isNaN(Number(name)) ? `"${name}"` : name}</span><span className="text-muted-foreground">: </span></>;
  const comma = !last && <span className="text-muted-foreground">,</span>;

  if (!isContainer(value)) {
    return (
      <div className="flex items-start gap-1 pl-4">
        <span className="min-w-0">{label}<Primitive value={value} />{comma}</span>
        {sensitive && <Badge tone="warning" className="ml-1.5 h-4 shrink-0 px-1 text-2xs">민감</Badge>}
      </div>
    );
  }

  const items = entriesOf(value);
  const [openBrace, closeBrace] = Array.isArray(value) ? ["[", "]"] : ["{", "}"];
  if (items.length === 0) return <div className="pl-4">{label}<span className="text-muted-foreground">{openBrace}{closeBrace}</span>{comma}</div>;

  return (
    <div>
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex items-start gap-0.5 border-0 bg-transparent p-0 text-left font-mono text-xs leading-6 shadow-none hover:bg-accent/60">
        <ChevronRight className={cn("mt-1 size-3.5 shrink-0 text-muted-foreground transition-transform", open && "rotate-90")} aria-hidden="true" />
        <span>{label}{open ? <span className="text-muted-foreground">{openBrace}</span> : <span className="text-muted-foreground">{openBrace} … {closeBrace} <span className="ml-1 text-xs">{summary(value)}</span>{comma}</span>}</span>
      </button>
      {open && (
        <>
          <div className="ml-[7px] border-l border-border pl-3">
            {items.map(([key, child], index) => <Node key={key} name={key} value={child} level={level + 1} depth={depth} last={index === items.length - 1} />)}
          </div>
          <div className="pl-4"><span className="text-muted-foreground">{closeBrace}</span>{comma}</div>
        </>
      )}
    </div>
  );
}

/** Collapsible JSON viewer in the style of the Chrome DevTools "Preview" pane. */
export function JsonTree({ value }: { value: unknown }) {
  const [view, setView] = useState({ depth: 2, nonce: 0 });
  return (
    <div className="rounded-md bg-muted">
      <div className="flex items-center justify-end gap-1.5 border-b border-border px-2 py-1.5">
        <ActionButton quiet className="h-7" onClick={() => setView((current) => ({ depth: 99, nonce: current.nonce + 1 }))}>모두 펼치기</ActionButton>
        <ActionButton quiet className="h-7" onClick={() => setView((current) => ({ depth: 1, nonce: current.nonce + 1 }))}>모두 접기</ActionButton>
      </div>
      <div className="max-h-[26rem] overflow-auto p-3 font-mono text-xs leading-6">
        <Node key={view.nonce} value={value} level={0} depth={view.depth} last />
      </div>
    </div>
  );
}
