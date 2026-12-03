import { useState } from "react";
import { RotateCcw, X } from "@/components/ui/icons";
import { t } from "@/i18n";
import { TACTIC_KO } from "../../constants/tacticNames";
import { Button } from "../ui/button";
import { confirm } from "../ui/confirm";
import { Input } from "../ui/input";
import { Notes } from "./FindingForm";
import { FormSection } from "./fields";
import { newId, type MethodItem, type ReportDoc } from "./types";

type Props = { doc: ReportDoc; disabled?: boolean; onChange: (change: (doc: ReportDoc) => ReportDoc, now?: boolean) => void };

const RESULT_LABEL: Record<string, string> = { confirmed: "확인됨", candidate: "사람 검토 대기", rejected: "평가 반려됨", not_reached: "미도달", unmeasured: "측정 안 됨", observed: "관찰됨", planned: "계획" };
/** A tactic by its Korean name; a group the author named is left as written. */
export const groupTitle = (group: string) => (TACTIC_KO[group] ? t(TACTIC_KO[group]) : group);

/**
 * What was meant to be tested and whether it was (Dradis's methodology checklist). It starts from what the Run says (the weaknesses its scenario
 * tests, the techniques its steps used) and the author can tick, annotate, add or remove lines. It is printed as an appendix.
 */
export function MethodologyPage({ doc, seed, disabled, onChange }: Props & { seed: MethodItem[] }) {
  const [group, setGroup] = useState("");
  const [name, setName] = useState("");
  const items = doc.methodology;
  const set = (id: string, patch: Partial<MethodItem>) => onChange((current) => ({ ...current, methodology: current.methodology.map((item) => (item.id === id ? { ...item, ...patch } : item)) }));
  const groups = [...new Set(items.map((item) => item.group))];
  const done = items.filter((item) => item.checked).length;
  const reset = async () => {
    if (items.length && !(await confirm({ title: t("Run 기준으로 다시 채울까요?"), description: t("지금의 체크와 메모는 사라집니다."), confirmLabel: t("다시 채우기"), destructive: true }))) return;
    onChange((current) => ({ ...current, methodology: seed.map((item) => ({ ...item, id: newId() })) }), true);
  };
  const add = () => {
    if (!name.trim()) return;
    onChange((current) => ({ ...current, methodology: [...current.methodology, { id: newId(), group: group.trim() || t("기타"), name: name.trim(), checked: false, result: "", note: "" }] }));
    setName("");
  };
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="m-0 min-w-0 flex-1 text-base font-semibold">{t("시험 범위")} <span className="text-sm font-normal tabular-nums text-muted-foreground">{done} / {items.length}</span></h2>
        <Button type="button" variant="outline" size="sm" disabled={disabled || !seed.length} onClick={() => void reset()}><RotateCcw />{items.length ? t("Run 기준으로 다시 채우기") : t("Run에서 가져오기")}</Button>
      </div>
      {groups.map((current) => (
        <FormSection key={current} title={groupTitle(current)}>
          {items.filter((item) => item.group === current).map((item) => (
            <div key={item.id} className="grid items-center gap-2 sm:grid-cols-[auto_minmax(0,1.4fr)_auto_minmax(0,1fr)_auto]">
              <input type="checkbox" className="size-4 accent-[var(--primary)]" checked={item.checked} disabled={disabled} aria-label={t("시험함")} onChange={(event) => set(item.id, { checked: event.target.checked })} />
              <Input value={item.name} disabled={disabled} aria-label={t("항목")} onChange={(event) => set(item.id, { name: event.target.value })} />
              {item.result ? <span className="whitespace-nowrap text-xs text-muted-foreground">{t(RESULT_LABEL[item.result])}</span> : <span />}
              <Input value={item.note} disabled={disabled} placeholder={t("메모")} aria-label={t("메모")} onChange={(event) => set(item.id, { note: event.target.value })} />
              <Button type="button" variant="ghost" size="icon" disabled={disabled} aria-label={t("삭제")} onClick={() => onChange((doc_) => ({ ...doc_, methodology: doc_.methodology.filter((entry) => entry.id !== item.id) }))}><X /></Button>
            </div>
          ))}
        </FormSection>
      ))}
      <FormSection title={t("항목 추가")}>
        <div className="flex flex-wrap items-center gap-2">
          <Input value={group} disabled={disabled} list="methodology-groups" placeholder={t("분류")} aria-label={t("분류")} className="w-44" onChange={(event) => setGroup(event.target.value)} />
          <datalist id="methodology-groups">{groups.map((item) => <option key={item} value={item} />)}</datalist>
          <Input value={name} disabled={disabled} placeholder={t("시험 항목")} aria-label={t("시험 항목")} className="min-w-[14rem] flex-1" onChange={(event) => setName(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter") add(); }} />
          <Button type="button" variant="outline" size="sm" disabled={disabled || !name.trim()} onClick={add}>{t("추가")}</Button>
        </div>
      </FormSection>
    </div>
  );
}

/** Notes about the whole report (Dradis's notes): who to ask, what to redo, what the customer said. Never part of an export. */
export function NotesPage({ doc, disabled, onChange }: Props) {
  return (
    <div className="flex flex-col gap-4">
      <h2 className="m-0 text-base font-semibold">{t("메모")}</h2>
      <Notes value={doc.notes} disabled={disabled} onChange={(notes) => onChange((current) => ({ ...current, notes }))} />
    </div>
  );
}
