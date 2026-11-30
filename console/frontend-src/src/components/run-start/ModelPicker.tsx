import { Check, ChevronDown, ChevronRight, Plus, X } from "@/components/ui/icons";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { useState } from "react";
import { ModelLogo } from "./ModelLogo";
import { AddModelDialog } from "./AddModelDialog";
import type { useRunForm } from "./useRunForm";

type Form = ReturnType<typeof useRunForm>;

/**
 * The models a Run is made with, as chips: pressing one adds or drops it (a Run is made for each), a model that is not in the list is added
 * below, and the providers behind them are managed from there. The way pentagi puts the provider next to what is being asked, not on another page.
 */
type Option = Form["modelOptions"][number];

/** One model as a chip: pressing it adds or drops it, and a model the person registered can be forgotten from the chip. */
function ModelChip({ form, option }: { form: Form; option: Option }) {
  const on = form.modelNames.includes(option.id);
  return (
    <span className={cn("inline-flex items-center rounded-lg border text-sm transition-colors", on ? "border-primary bg-primary/10" : "border-border text-muted-foreground hover:text-foreground")}>
      <button type="button" aria-pressed={on} onClick={() => form.changeModels(on ? form.modelNames.filter((name) => name !== option.id) : [...form.modelNames, option.id])} className={cn("flex items-center gap-1.5 rounded-lg border-0 bg-transparent py-1.5 text-sm shadow-none", option.registered ? "pl-3 pr-1.5" : "px-3", on && "text-foreground")}>
        <ModelLogo model={option.label} provider={option.hint} />{option.label}{on && <Check className="size-3.5 text-primary" aria-hidden />}
      </button>
      {option.registered && <button type="button" aria-label={t("{name} 등록 삭제", { name: option.label })} onClick={() => void form.removeRegisteredModel(option.id)} className="mr-1.5 grid size-4 place-items-center rounded-full border-0 bg-transparent p-0 text-muted-foreground shadow-none hover:bg-destructive/15 hover:text-destructive [&_svg]:size-3"><X /></button>}
    </span>
  );
}

/**
 * The models a Run is made with (a Run is made for each). The chosen ones are on top; the rest wait behind one toggle, grouped by the provider that
 * serves them, so a long list does not push the form down. A model that is not in the list is added below, with the providers behind them.
 */
export function ModelPicker({ form, chips = true }: { form: Form; chips?: boolean }) {
  const [listOpen, setListOpen] = useState(false);
  const chosen = form.modelOptions.filter((option) => form.modelNames.includes(option.id));
  const others = form.modelOptions.filter((option) => !form.modelNames.includes(option.id));
  const groups = [...others.reduce((map, option) => map.set(option.hint || t("기타"), [...(map.get(option.hint || t("기타")) ?? []), option]), new Map<string, Option[]>())];
  const showList = listOpen || chosen.length === 0;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2" role="group" aria-label={t("모델")}>
        {chips && chosen.map((option) => <ModelChip key={option.id} form={form} option={option} />)}
        {chips && others.length > 0 && chosen.length > 0 && (
          <button type="button" aria-expanded={showList} onClick={() => setListOpen(!listOpen)} className="inline-flex items-center gap-1 rounded-lg border-0 bg-transparent px-2 py-1.5 text-sm font-normal text-muted-foreground shadow-none hover:text-foreground [&_svg]:size-3.5">
            {showList ? <ChevronDown /> : <ChevronRight />}{t("다른 모델 {n}개", { n: others.length })}
          </button>
        )}
        <button type="button" aria-expanded={form.addingModel} onClick={() => form.setAddingModel(!form.addingModel)} className="inline-flex items-center gap-1 rounded-lg border border-dashed border-border bg-transparent px-3 py-1.5 text-sm font-normal text-muted-foreground shadow-none hover:text-foreground [&_svg]:size-3.5"><Plus />{t("모델 추가")}</button>
      </div>
      {chips && showList && groups.length > 0 && (
        <div className="space-y-2.5 rounded-lg border border-border bg-muted/30 px-3 py-3">
          {groups.map(([provider, options]) => (
            <div key={provider} className="flex items-start gap-3">
              <span className="w-24 shrink-0 break-words pt-2 text-xs text-muted-foreground">{provider}</span>
              <div className="flex min-w-0 flex-1 flex-wrap gap-2">{options.map((option) => <ModelChip key={option.id} form={form} option={option} />)}</div>
            </div>
          ))}
        </div>
      )}
      <AddModelDialog form={form} open={form.addingModel} onClose={() => form.setAddingModel(false)} />
    </div>
  );
}
