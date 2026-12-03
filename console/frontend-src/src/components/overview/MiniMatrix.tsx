import { useMemo } from "react";
import { t, getLang } from "@/i18n";
import { cn } from "@/lib/utils";
import { Tooltip } from "@/components/ui/tremor/Tooltip";
import { tacticLabel } from "../attack/attackData";
import type { Technique } from "./findingsFeed";
import { miniMatrix } from "./matrixCells";

const ROWS = 3;

/** One or two letters under a column that has a reached weakness, so the tactic can be read at a glance; the full name is in the tooltip of its cells. */
const ABBREVIATION: Record<string, { ko: string; en: string }> = {
  TA0043: { ko: "정", en: "Re" }, TA0042: { ko: "원", en: "Rd" }, TA0001: { ko: "초", en: "Ia" }, TA0002: { ko: "실", en: "Ex" },
  TA0003: { ko: "지", en: "Pe" }, TA0004: { ko: "권", en: "Pr" }, TA0005: { ko: "은", en: "St" }, TA0112: { ko: "방", en: "Di" },
  TA0006: { ko: "증", en: "Ca" }, TA0007: { ko: "탐", en: "Ds" }, TA0008: { ko: "측", en: "Lm" }, TA0009: { ko: "수", en: "Co" },
  TA0011: { ko: "명", en: "C2" }, TA0010: { ko: "유", en: "Xf" }, TA0040: { ko: "영", en: "Im" },
};

/**
 * A small ATT&CK matrix: one column per tactic, left to right in the order of an attack, and a cell for each technique the red
 * team tried there. A cell is the accent colour, the stronger the more of the attempts succeeded; grey when every attempt failed. A column with no
 * cell is a tactic nothing was tried against. Pressing a cell narrows the findings below to that technique.
 */
export function MiniMatrix({ techniques, selected, onSelect }: { techniques: Technique[]; selected?: string; onSelect: (technique: string | undefined) => void }) {
  const columns = useMemo(() => miniMatrix(techniques, ROWS), [techniques]);
  const english = getLang() === "en";
  if (columns.every((column) => column.total === 0)) return null;
  return (
    <div role="group" aria-label="ATT&CK" className="grid w-full grid-cols-[repeat(15,minmax(0,1fr))] gap-x-[3px] gap-y-[3px]">
      {columns.map(({ tactic, cells, total }) => (
        <div key={tactic.id} className="flex flex-col items-stretch">
          <div className="flex h-[34px] flex-col-reverse justify-start gap-[2px]">
            {cells.length === 0 ? <i className="block h-[3px] rounded-full bg-border" aria-hidden /> : cells.map((cell) => (
              <Tooltip key={cell.id} asChild side="top" sideOffset={6} content={<><span className="block font-medium">{tacticLabel(tactic, english)}</span><span className="block">{cell.id} {cell.name}</span><span className="block text-xs opacity-70">{t("도달")} {cell.reached}/{cell.evaluated}</span></>}>
                <button
                  type="button"
                  aria-pressed={selected === cell.id}
                  aria-label={`${tacticLabel(tactic, english)} ${cell.id} ${cell.reached}/${cell.evaluated}`}
                  onClick={() => onSelect(selected === cell.id ? undefined : cell.id)}
                  className={cn("block h-2.5 w-full rounded-[2px] border-0 p-0 shadow-none outline-none focus-visible:ring-2 focus-visible:ring-ring", cell.reached > 0 ? "bg-primary" : "bg-muted-foreground/30", selected === cell.id && "ring-2 ring-foreground")}
                  style={cell.reached > 0 ? { opacity: 0.3 + 0.7 * cell.share } : undefined}
                />
              </Tooltip>
            ))}
          </div>
          {/* Named only where a weakness was reached; the other columns keep the space so the grid stays aligned. The cells' tooltip carries the full name. */}
          <span className="mt-[3px] h-[9px] text-center text-[9px] font-medium leading-none text-foreground" aria-hidden>
            {cells.some((cell) => cell.reached > 0) ? ABBREVIATION[tactic.id]?.[english ? "en" : "ko"] : null}
          </span>
        </div>
      ))}
    </div>
  );
}
