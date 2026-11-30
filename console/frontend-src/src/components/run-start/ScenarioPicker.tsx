import { t } from "@/i18n";
import { useMemo, useState } from "react";
import { Search } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { Input } from "@/components/ui/input";

export type ScenarioPickerOption = { id: string; label: string; hint?: string; /** Filter chip this scenario belongs to (e.g. its environment). */ group?: string };

/**
 * Searchable multi-select list of scenarios. The id leads each row (titles repeat across variants),
 * and the list fills whatever height its parent gives it, so there is only one scrollbar.
 */
export function ScenarioPicker({ options, selected, onChange, loading = false, className }: {
  options: ScenarioPickerOption[];
  selected: string[];
  onChange: (selected: string[]) => void;
  loading?: boolean;
  className?: string;
}) {
  const [query, setQuery] = useState("");
  const [onlySelected, setOnlySelected] = useState(false);
  const [group, setGroup] = useState("");
  const groups = useMemo(() => {
    const counts = new Map<string, number>();
    for (const option of options) if (option.group) counts.set(option.group, (counts.get(option.group) ?? 0) + 1);
    return [...counts.entries()].sort((a, b) => b[1] - a[1]);
  }, [options]);
  const picked = useMemo(() => new Set(selected), [selected]);
  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return options.filter((option) => (!group || option.group === group) && (!onlySelected || picked.has(option.id)) && (!q || `${option.id} ${option.label} ${option.hint ?? ""}`.toLowerCase().includes(q)));
  }, [options, query, onlySelected, picked, group]);
  const allVisible = visible.length > 0 && visible.every((option) => picked.has(option.id));

  const toggle = (id: string) => onChange(picked.has(id) ? selected.filter((item) => item !== id) : [...selected, id]);
  const toggleVisible = () => {
    if (allVisible) onChange(selected.filter((id) => !visible.some((option) => option.id === id)));
    else onChange([...selected, ...visible.filter((option) => !picked.has(option.id)).map((option) => option.id)]);
  };

  return (
    <div className={cn("flex min-h-0 flex-col", className)} role="group" aria-label={t("시나리오")}>
      <div className="flex flex-col gap-2 px-5 pb-3">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input className="pl-9" aria-label={t("시나리오 검색")} placeholder={t("ID, 제목 검색")} value={query} onChange={(event) => setQuery(event.target.value)} />
        </div>
        {groups.length > 1 && (
          <div className="flex flex-wrap gap-1.5" role="group" aria-label={t("환경별 보기")}>
            {[["", options.length] as const, ...groups].map(([name, count]) => (
              <button key={name || "all"} type="button" aria-pressed={group === name} onClick={() => setGroup(name)} className={cn("rounded-full border px-2.5 py-0.5 text-xs font-normal shadow-none", group === name ? "border-primary bg-primary/10 text-primary" : "border-border bg-transparent text-muted-foreground hover:text-foreground")}>
                {name || t("전체")} <span className="tabular-nums opacity-70">{count}</span>
              </button>
            ))}
          </div>
        )}
        <div className="flex items-center gap-1 text-xs">
          <span className="mr-auto tabular-nums text-muted-foreground">{t("{n}개 선택", { n: selected.length })}</span>
          <button type="button" aria-pressed={onlySelected} disabled={selected.length === 0 && !onlySelected} onClick={() => setOnlySelected((value) => !value)} className={cn("rounded-md border-0 px-2 py-1 text-xs font-normal shadow-none disabled:opacity-40", onlySelected ? "bg-accent text-foreground" : "bg-transparent text-muted-foreground hover:text-foreground")}>
            {t("선택만 보기")}
          </button>
          {visible.length > 1 && (
            <button type="button" onClick={toggleVisible} className="rounded-md border-0 bg-transparent px-2 py-1 text-xs font-normal text-primary shadow-none hover:underline">
              {allVisible ? t("선택 해제") : query ? t("검색 결과 선택") : t("전체 선택")}
            </button>
          )}
        </div>
      </div>
      <ul className="m-0 min-h-0 max-h-64 flex-1 list-none overflow-y-auto border-t border-border/60 p-0 md:max-h-none">
        {visible.map((option) => (
          <li key={option.id}>
            <label className={cn("flex cursor-pointer items-center gap-3 px-5 py-2.5 text-sm hover:bg-accent/50", picked.has(option.id) && "bg-accent/40")} title={option.hint ? `${option.label}\n${option.hint}` : option.label}>
              <input type="checkbox" className="size-4 shrink-0 accent-[var(--primary)]" checked={picked.has(option.id)} onChange={() => toggle(option.id)} />
              <code className="shrink-0 text-xs font-medium text-muted-foreground">{option.id}</code>
              {option.label && <span className="min-w-0 truncate">{option.label}</span>}
              {!group && option.group && <span className="ml-auto shrink-0 rounded-full bg-secondary px-2 py-0.5 text-xs text-muted-foreground">{option.group}</span>}
            </label>
          </li>
        ))}
        {visible.length === 0 && (
          <li className="px-5 py-10 text-center text-xs text-muted-foreground">
            {loading ? t("시나리오 불러오는 중…") : options.length ? t("검색 결과가 없습니다.") : t("사용 가능한 시나리오가 없습니다")}
          </li>
        )}
      </ul>
    </div>
  );
}
