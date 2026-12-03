import { t } from "@/i18n";
import { useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/input";
import { Sheet } from "@/components/ui/sheet";
import { ChecklistPicker } from "../run-start/ChecklistPicker";
import type { ControlCatalog } from "./useControls";

/** Choose which framework controls a scenario is meant to exercise. */
export function ControlLinkSheet({ scenarioId, catalog, onClose }: { scenarioId: string; catalog: ControlCatalog; onClose: () => void }) {
  const initial = catalog.links[scenarioId] ?? [];
  const [selected, setSelected] = useState<string[]>(initial);
  const [framework, setFramework] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const options = useMemo(
    () => catalog.controls
      .filter((control) => !framework || control.framework === framework)
      .map((control) => ({ id: control.id, label: control.title, hint: `${control.id}${control.category ? ` · ${control.category}` : ""}` })),
    [catalog.controls, framework],
  );
  const activeFramework = catalog.frameworks.find((item) => item.key === framework);
  const changed = selected.length !== initial.length || selected.some((id) => !initial.includes(id));

  const save = async () => {
    setSaving(true);
    setError("");
    try {
      await catalog.saveLinks(scenarioId, selected);
      onClose();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : t("저장하지 못했습니다."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Sheet open onClose={onClose} title={t("검증 항목 연결")} description={scenarioId} className="max-w-2xl" bodyClassName="flex flex-col overflow-hidden p-0">
      <div className="flex min-h-0 flex-1 flex-col gap-3 p-5">
        <p className="m-0 text-sm text-muted-foreground">{t("이 시나리오가 시험하는 검증 항목을 고르세요. 결과 판정에는 영향을 주지 않는 표시입니다.")}</p>
        {activeFramework?.note && <p className="m-0 rounded-md border border-border bg-secondary/40 px-3 py-2 text-xs text-muted-foreground">{activeFramework.note}</p>}
        <ChecklistPicker
          className="min-h-0 flex-1"
          listClassName="min-h-0 flex-1"
          ariaLabel={t("검증 항목")}
          searchable
          searchPlaceholder={t("ID, 항목명, 분류 검색")}
          options={options}
          selected={selected}
          onChange={setSelected}
          emptyText={t("검증 항목 카탈로그가 비어 있습니다")}
          leading={
            <Select aria-label={t("프레임워크")} value={framework} onChange={(event) => setFramework(event.target.value)} className="h-8 w-44 shrink-0">
              <option value="">{t("모든 프레임워크")}</option>
              {catalog.frameworks.map((item) => <option key={item.key} value={item.key}>{item.label} · {t("{n}개", { n: item.total })}</option>)}
            </Select>
          }
        />
      </div>
      <div className="flex shrink-0 flex-col gap-2 border-t border-border bg-background px-5 py-3">
        {error && <p role="alert" className="m-0 text-sm text-destructive">{error}</p>}
        <div className="flex items-center gap-2">
          <span className="text-xs text-muted-foreground">{t("{n}개 선택됨", { n: selected.length })}</span>
          <Button variant="outline" className="ml-auto" onClick={onClose}>{t("취소")}</Button>
          <Button onClick={() => void save()} disabled={!changed || saving}>{saving ? t("저장하는 중…") : t("저장")}</Button>
        </div>
      </div>
    </Sheet>
  );
}
