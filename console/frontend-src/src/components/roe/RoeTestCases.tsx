import { t } from "@/i18n";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { ACTIONS, POLICY_VERDICT_LABEL, type TestCase } from "./model";

export function RoeTestCases({ tests, readonly, onChange }: { tests: TestCase[]; readonly: boolean; onChange: (tests: TestCase[]) => void }) {
  const change = (index: number, patch: Partial<TestCase>) => onChange(tests.map((item, at) => at === index ? { ...item, ...patch } : item));
  return <fieldset disabled={readonly} className="m-0 min-w-0 border-0 p-0">
    <div className="flex flex-col gap-3">
      {tests.map((test, index) => <div key={test.id} className="grid gap-3 rounded-lg border border-border p-3 md:grid-cols-3">
        <label className="flex min-w-0 flex-col gap-1 text-xs">{t("대상")}<Input value={test.target} onChange={event => change(index, { target: event.target.value })} /></label>
        <label className="flex min-w-0 flex-col gap-1 text-xs">{t("행위")}<Select value={test.action} onChange={event => change(index, { action: event.target.value })}>{!ACTIONS.some(([id]) => id === test.action) && <option value={test.action}>{test.action}</option>}{ACTIONS.map(([id, name]) => <option key={id} value={id}>{t(name)}</option>)}</Select></label>
        <label className="flex min-w-0 flex-col gap-1 text-xs">{t("기대 판정")}<Select value={test.expect} onChange={event => change(index, { expect: event.target.value as TestCase["expect"] })}>{Object.entries(POLICY_VERDICT_LABEL).map(([id, name]) => <option key={id} value={id}>{t(name)}</option>)}</Select></label>
        <label className="flex min-w-0 flex-col gap-1 text-xs">{t("시각")}<Input type="datetime-local" value={test.at} onChange={event => change(index, { at: event.target.value })} /></label>
        <label className="flex min-w-0 flex-col gap-1 text-xs md:col-span-2">{t("메모")}<Input value={test.note} onChange={event => change(index, { note: event.target.value })} /></label>
        {!readonly && <Button className="justify-self-start" variant="ghost" size="sm" onClick={() => onChange(tests.filter((_, at) => at !== index))}>{t("테스트 삭제")}</Button>}
      </div>)}
      {!readonly && <Button className="self-start" variant="outline" size="sm" onClick={() => onChange([...tests, { id: crypto.randomUUID(), target: "", action: ACTIONS[3][0], expect: "allow", at: "", note: "" }])}>{t("테스트 케이스 추가")}</Button>}
    </div>
  </fieldset>;
}
