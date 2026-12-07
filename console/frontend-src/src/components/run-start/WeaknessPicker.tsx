import { useState } from "react";
import { Popover } from "radix-ui";
import { Check, Plus, X } from "@/components/ui/icons";
import { Search } from "@/components/ui/kit";
import { t, useLang } from "@/i18n";
import { cn } from "@/lib/utils";
import { MAX_WEAKNESSES, matchingWeaknesses, weaknessById, weaknessLabel } from "./weaknessCatalog.ts";

const idsOf = (entry: { cwe: string; owasp: string; attack: string }) => `${entry.cwe} · ${entry.owasp} · ${entry.attack}`;

/** The weaknesses a Run is aimed at, chosen from the catalog by name, CWE, OWASP category or ATT&CK id; shown as chips with their ids kept quiet. */
export function WeaknessPicker({ value, onChange }: { value: string[]; onChange: (next: string[]) => void }) {
  useLang();
  const [query, setQuery] = useState("");
  const full = value.length >= MAX_WEAKNESSES;
  const toggle = (id: string) => onChange(value.includes(id) ? value.filter((item) => item !== id) : full ? value : [...value, id]);
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {value.map((id) => {
        const entry = weaknessById(id);
        if (!entry) return null;
        return (
          <button key={id} type="button" onClick={() => toggle(id)} aria-label={t("{name} 빼기", { name: weaknessLabel(entry) })} title={idsOf(entry)} className="inline-flex h-7 items-center gap-1.5 rounded-md border-0 bg-muted px-2 text-xs font-normal text-foreground shadow-none hover:bg-accent">
            {weaknessLabel(entry)}<span className="font-mono text-2xs text-muted-foreground">{entry.cwe}</span><X className="size-3 text-muted-foreground" aria-hidden />
          </button>
        );
      })}
      <Popover.Root onOpenChange={(open) => { if (!open) setQuery(""); }}>
        <Popover.Trigger asChild>
          <button type="button" className="inline-flex h-7 items-center gap-1 rounded-md border border-dashed border-input bg-transparent px-2 text-xs font-normal text-muted-foreground shadow-none hover:bg-accent hover:text-foreground"><Plus className="size-3.5" aria-hidden />{value.length === 0 ? t("공격 방법 고르기") : t("추가")}</button>
        </Popover.Trigger>
        <Popover.Portal>
          <Popover.Content align="start" sideOffset={6} className="z-50 w-[30rem] max-w-[calc(100vw-2rem)] rounded-lg border border-border bg-popover p-1.5 shadow-lg outline-none">
            <div className="p-1"><Search value={query} placeholder={t("이름, CWE, OWASP, ATT&CK")} aria-label={t("공격 방법 검색")} onChange={(_event: unknown, change: { value: string }) => setQuery(change.value)} /></div>
            <ul className="m-0 max-h-64 list-none overflow-y-auto p-0">
              {matchingWeaknesses(query).map((entry) => {
                const on = value.includes(entry.id);
                return (
                  <li key={entry.id}>
                    <button type="button" role="checkbox" aria-checked={on} disabled={!on && full} onClick={() => toggle(entry.id)} className={cn("flex h-9 w-full items-center gap-2 rounded-md border-0 bg-transparent px-2 text-left text-sm font-normal shadow-none hover:bg-accent", !on && full && "opacity-50")}>
                      <span className="grid size-4 shrink-0 place-items-center">{on && <Check className="size-3.5 text-primary" aria-hidden />}</span>
                      <span className="min-w-0 flex-1 truncate" title={weaknessLabel(entry)}>{weaknessLabel(entry)}</span>
                      <span className="shrink-0 font-mono text-2xs text-muted-foreground">{idsOf(entry)}</span>
                    </button>
                  </li>
                );
              })}
              {matchingWeaknesses(query).length === 0 && <li className="px-3 py-4 text-center text-sm text-muted-foreground">{t("검색 결과가 없습니다")}</li>}
            </ul>
          </Popover.Content>
        </Popover.Portal>
      </Popover.Root>
    </div>
  );
}
