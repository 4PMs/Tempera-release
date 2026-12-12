import { useEffect, useMemo, useRef, useState } from "react";
import { Check, ChevronDown, ChevronRight, ListFilter, X } from "@/components/ui/icons";
import { Popover } from "radix-ui";
import { t, useLang } from "@/i18n";
import { cn } from "@/lib/utils";
import { Search as KitSearch } from "@/components/ui/kit";
import { useScenarioTaxonomy } from "../scenario-library/useScenarioTaxonomy";
import { facets, metaLine, tagText, tagsOf } from "./scenarioTags";
import type { Scenario } from "../scenario/types";
import type { useRunForm } from "./useRunForm";
import { builderText } from "../scenario-builder/catalogCopy";
import { SCENARIO_COPY } from "../scenario-library/scenarioCopy";
import { useKorean } from "@/lib/koreanText";

type Form = ReturnType<typeof useRunForm>;

export const ENV_DOT: Record<string, string> = { active: "bg-success-solid", pending: "bg-warning-solid", disabled: "bg-muted-foreground/50" };

/** An environment's name with the generated id inside it (`crapi-b5fc307f3e5f-v1`) set back, so the part a person reads stands out. */
function EnvName({ name }: { name: string }) {
  return <>{name.split(/(-[0-9a-f]{10,}(?=-|$))/).map((part, index) => (index % 2 === 1 ? <span key={index} className="text-muted-foreground">{part}</span> : part))}</>;
}

/** One standard's categories in the filter menu: a few quiet rows, one of them chosen at most. */
function FacetList({ title, options, value, onChange }: { title: string; options: Array<{ id: string; label: string }>; value: string; onChange: (next: string) => void }) {
  if (options.length === 0) return null;
  return (
    <div className="flex flex-col py-1 first:pt-0">
      <div className="px-2 pb-1 pt-1.5 text-xs text-muted-foreground">{title}</div>
      <ul className="m-0 max-h-44 list-none overflow-y-auto p-0">
        {options.map((option) => {
          const on = value === option.id;
          return (
            <li key={option.id}>
              <button type="button" role="checkbox" aria-checked={on} onClick={() => onChange(on ? "" : option.id)} className="flex h-8 w-full items-center gap-2 rounded-md border-0 bg-transparent px-2 text-left text-sm font-normal shadow-none hover:bg-accent">
                <span className="grid size-4 shrink-0 place-items-center">{on && <Check className="size-3.5 text-primary" aria-hidden />}</span>
                <span className="min-w-0 flex-1 truncate" title={option.label}>{option.label}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/** A checkbox that can show "some of them", for a group whose members are partly picked. */
function TriCheck({ state, label, onChange }: { state: "all" | "some" | "none"; label: string; onChange: () => void }) {
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => { if (ref.current) ref.current.indeterminate = state === "some"; }, [state]);
  return <input ref={ref} type="checkbox" aria-label={label} checked={state === "all"} onChange={onChange} className="size-4 shrink-0 accent-[var(--primary)]" />;
}

/**
 * Scenarios are grouped by their catalog environment for browsing. The target environment is selected separately for each Run.
 */
export function ScenarioTree({ form, scenarios, loading, error, onRetry }: { form: Form; scenarios: Scenario[]; loading: boolean; error?: string | null; onRetry?: () => void }) {
  const lang = useLang();
  const ko = useKorean(scenarios.flatMap((item) => [
    SCENARIO_COPY[item.id]?.title ?? builderText(item.title ?? ""),
    SCENARIO_COPY[item.id]?.summary ?? builderText(item.summary ?? ""),
  ]));
  const display = (item: Scenario, field: "title" | "summary") => lang === "ko"
    ? SCENARIO_COPY[item.id]?.[field] ?? ko(builderText(item[field] ?? ""))
    : item[field] ?? "";
  const taxonomy = useScenarioTaxonomy();
  const options = useMemo(() => facets(scenarios.map((item) => taxonomy[item.id])), [scenarios, taxonomy, lang]);
  const [owaspFilter, setOwaspFilter] = useState("");
  const [attackFilter, setAttackFilter] = useState("");
  const [query, setQuery] = useState("");
  const [closed, setClosed] = useState<Record<string, boolean>>({});
  // Which groups opened closed. Seeded once per group when it first appears (a long catalogue starts folded, a short
  // one does not); from then on only the arrow decides. Computing it on every render instead made a group fold itself
  // the moment its last checkbox was cleared, which is exactly what unchecking a scenario does.
  const seeded = useRef<Set<string>>(new Set());
  const groups = useMemo(() => {
    const q = query.trim().toLowerCase();
    const byEnvironment = new Map<string, Scenario[]>();
    for (const item of scenarios) {
      const tags = tagsOf(taxonomy[item.id]);
      if (q && !`${item.id} ${item.title ?? ""} ${item.summary ?? ""} ${display(item, "title")} ${display(item, "summary")} ${item.category ?? ""} ${tagText(taxonomy[item.id])}`.toLowerCase().includes(q)) continue;
      if (owaspFilter && !tags.owasp.includes(owaspFilter)) continue;
      if (attackFilter && !tags.attack.includes(attackFilter)) continue;
      const key = item.environment || "";
      byEnvironment.set(key, [...(byEnvironment.get(key) ?? []), item]);
    }
    return [...byEnvironment.entries()].map(([name, items]) => ({ name, items, environment: form.environments.find((entry) => entry.name === name) }));
  }, [scenarios, query, form.environments, lang, ko, taxonomy, owaspFilter, attackFilter]);
  const pick = (ids: string[], on: boolean) => {
    const kept = form.scenarioIds.filter((id) => !ids.includes(id));
    form.setScenarioIds(on ? [...new Set([...kept, ...ids])] : kept);
  };
  // A group's opening state is decided once, when the group first appears: seeds `closed` for the groups that start
  // folded, so a later change of the selection never re-decides it.
  const groupNames = groups.map((group) => group.name).join("|");
  useEffect(() => {
    const fresh = groups.filter((group) => !seeded.current.has(group.name));
    if (fresh.length === 0) return;
    for (const group of fresh) seeded.current.add(group.name);
    setClosed((current) => fresh.reduce<Record<string, boolean>>((next, group) => {
      const startClosed = scenarios.length > 12 && !group.items.some((item) => form.scenarioIds.includes(item.id));
      return { ...next, [group.name]: startClosed };
    }, current));
    // Only when the groups themselves change; the selection is read for the groups that are new here.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [groupNames]);
  if (scenarios.length === 0) {
    if (loading) return <p className="m-0 py-8 text-center text-sm text-muted-foreground">{t("불러오는 중…")}</p>;
    if (error) return (
      <div role="alert" className="flex flex-col items-center gap-3 rounded-lg border border-destructive/40 bg-destructive/10 px-4 py-6 text-center text-sm text-destructive">
        <p className="m-0">{t("시나리오를 불러오지 못했습니다: {message}", { message: error })}</p>
        {onRetry && <button type="button" onClick={onRetry} className="rounded-lg border border-current bg-transparent px-3 py-1.5 text-xs font-medium shadow-none hover:bg-destructive/10">{t("다시 시도")}</button>}
      </div>
    );
    return <p className="m-0 py-8 text-center text-sm text-muted-foreground">{t("등록된 시나리오가 없습니다")}</p>;
  }
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2">
        <div className="min-w-0 flex-1">
          <KitSearch value={query} onChange={(_event: unknown, change: { value: string }) => setQuery(change.value)} placeholder={t("ID, 제목, CWE·OWASP·ATT&CK 검색")} aria-label={t("시나리오 검색")} />
        </div>
        {(options.owasp.length > 0 || options.attack.length > 0) && (
          <Popover.Root>
            <Popover.Trigger asChild>
              <button type="button" aria-label={t("분류 필터")} className={cn("grid size-8 shrink-0 place-items-center rounded-lg border bg-background shadow-none transition-colors hover:bg-accent hover:text-foreground", owaspFilter || attackFilter ? "border-primary text-primary" : "border-input text-muted-foreground")}><ListFilter className="size-4" /></button>
            </Popover.Trigger>
            <Popover.Portal>
              <Popover.Content align="end" sideOffset={6} className="z-50 w-72 rounded-lg border border-border bg-popover p-1.5 shadow-lg outline-none">
                <FacetList title="OWASP Top 10" options={options.owasp} value={owaspFilter} onChange={setOwaspFilter} />
                <FacetList title={t("ATT&CK 기법")} options={options.attack} value={attackFilter} onChange={setAttackFilter} />
              </Popover.Content>
            </Popover.Portal>
          </Popover.Root>
        )}
      </div>
      {(owaspFilter || attackFilter) && (
        <div className="flex flex-wrap items-center gap-1.5">
          {[{ id: owaspFilter, label: options.owasp.find((option) => option.id === owaspFilter)?.label, clear: () => setOwaspFilter("") }, { id: attackFilter, label: options.attack.find((option) => option.id === attackFilter)?.label, clear: () => setAttackFilter("") }]
            .filter((chip) => chip.id)
            .map((chip) => (
              <button key={chip.id} type="button" onClick={chip.clear} aria-label={t("{name} 필터 해제", { name: chip.label ?? chip.id })} className="inline-flex max-w-full items-center gap-1 rounded-md border-0 bg-muted px-2 py-0.5 text-xs font-normal text-foreground shadow-none hover:bg-accent">
                <span className="truncate">{chip.label ?? chip.id}</span><X className="size-3 shrink-0 text-muted-foreground" aria-hidden />
              </button>
            ))}
        </div>
      )}
      <ul className="m-0 max-h-72 list-none divide-y divide-border overflow-y-auto rounded-lg border border-border p-0" role="tree">
        {groups.length === 0 && <li className="px-4 py-8 text-center text-sm text-muted-foreground">{t("검색 결과가 없습니다")}</li>}
        {groups.map(({ name, items, environment }) => {
          const ids = items.map((item) => item.id);
          const chosen = ids.filter((id) => form.scenarioIds.includes(id)).length;
          const state = chosen === 0 ? "none" : chosen === ids.length ? "all" : "some";
          const isClosed = query.trim() ? false : closed[name] ?? false;
          const label = name === "__shared__" ? t("공통 시나리오") : environment?.display_name || name || t("환경 미지정");
          return (
            <li key={name || "none"} role="treeitem" aria-expanded={!isClosed}>
              <div className="flex h-10 items-center gap-2.5 bg-muted/40 px-3">
                <button type="button" aria-label={isClosed ? t("펼치기") : t("접기")} onClick={() => setClosed({ ...closed, [name]: !isClosed })} className="grid size-5 place-items-center rounded border-0 bg-transparent p-0 text-muted-foreground shadow-none hover:text-foreground">{isClosed ? <ChevronRight className="size-4" /> : <ChevronDown className="size-4" />}</button>
                <TriCheck state={state} label={label} onChange={() => pick(ids, state !== "all")} />
                {environment?.status && environment.status !== "active" && <i className={cn("size-2 rounded-full", ENV_DOT[environment.status])} aria-hidden />}
                <span className="min-w-0 flex-1 truncate text-sm font-medium"><EnvName name={label} /></span>
                {environment?.base_url && <code className="max-w-48 truncate text-xs text-muted-foreground max-md:hidden">{environment.base_url}</code>}
                <span className="shrink-0 text-xs tabular-nums text-muted-foreground">{chosen}/{ids.length}</span>
              </div>
              {!isClosed && (
                <ul className="m-0 list-none p-0" role="group">
                  {items.map((item) => {
                    const on = form.scenarioIds.includes(item.id);
                    return (
                      <li key={item.id} role="treeitem" aria-selected={on}>
                        <label className={cn("flex cursor-pointer items-start gap-2.5 py-2 pl-[42px] pr-3 hover:bg-accent/40", on && "bg-muted/60")}>
                          <input type="checkbox" checked={on} onChange={() => pick([item.id], !on)} className="mt-0.5 size-4 shrink-0 accent-[var(--primary)]" />
                          <span className="min-w-0 flex-1">
                            <span className="flex items-baseline gap-2"><code className="shrink-0 text-xs">{item.id}</code><span className="truncate text-sm">{item.title && item.title !== item.id ? display(item, "title") : ""}</span>{item.category && <span className="ml-auto shrink-0 rounded bg-secondary px-1.5 py-0.5 text-2xs text-muted-foreground">{item.category}</span>}</span>
                            {((item.summary && item.summary !== item.title) || metaLine(tagsOf(taxonomy[item.id]))) && (
                              <span className="flex items-baseline gap-3">
                                <span className="min-w-0 flex-1 truncate text-xs text-muted-foreground">{item.summary && item.summary !== item.title ? display(item, "summary") : ""}</span>
                                {metaLine(tagsOf(taxonomy[item.id])) && <span className="shrink-0 font-mono text-2xs tracking-normal text-muted-foreground" title={tagText(taxonomy[item.id])}>{metaLine(tagsOf(taxonomy[item.id]))}</span>}
                              </span>
                            )}
                          </span>
                        </label>
                      </li>
                    );
                  })}
                </ul>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
