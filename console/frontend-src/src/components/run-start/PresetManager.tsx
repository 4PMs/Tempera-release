import { useCallback, useEffect, useRef, useState } from "react";
import { api, type RunPreset } from "@/api/client";
import { t } from "@/i18n";
import { Field } from "@/components/ui/field";
import { Button, Message, Modal, Text } from "@/components/ui/kit";
import type { useRunForm } from "./useRunForm";

type Form = ReturnType<typeof useRunForm>;

/** Settings kept to start from again: what the page has now is saved under a name, and a saved one is put back on the page. */
export function PresetManager({ form, open, onClose }: { form: Form; open: boolean; onClose: () => void }) {
  const returnFocus = useRef<null>(null);
  const [presets, setPresets] = useState<RunPreset[]>([]);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(() => api.getRunPresets().then((body) => setPresets(body.presets)).catch(() => setPresets([])), []);
  useEffect(() => { if (open) { void load(); setError(""); } }, [open, load]);

  const run = async (action: () => Promise<unknown>, failed: string) => {
    setBusy(true); setError("");
    try { await action(); await load(); } catch (failure) { setError(failure instanceof Error ? failure.message : failed); } finally { setBusy(false); }
  };
  const save = () => run(async () => { await api.putRunPreset(name.trim(), form.snapshot()); setName(""); }, t("저장하지 못했습니다"));

  return (
    <Modal open={open} returnFocus={returnFocus} onRequestClose={onClose} style={{ width: 520 }}>
      <Modal.Header title={t("프리셋")} onRequestClose={onClose} />
      <Modal.Body>
        <div className="flex flex-col gap-5">
          {presets.length > 0 ? (
            <ul className="m-0 list-none divide-y divide-border overflow-hidden rounded-lg border border-border p-0">
              {presets.map((preset) => (
                <li key={preset.name} className="flex items-center gap-2 px-3 py-2 text-sm">
                  <span className="min-w-0 flex-1 truncate">{preset.name}</span>
                  <Button appearance="subtle" label={t("불러오기")} disabled={busy} onClick={() => { form.applySnapshot(preset.snapshot); onClose(); }} />
                  <Button appearance="subtle" label={t("삭제")} disabled={busy} onClick={() => void run(() => api.deleteRunPreset(preset.name), t("삭제하지 못했습니다"))} />
                </li>
              ))}
            </ul>
          ) : <p className="m-0 text-sm text-muted-foreground">{t("저장한 프리셋이 없습니다")}</p>}
          <Field label={t("지금 설정을 저장")}>
            <div className="flex gap-2">
              <div className="min-w-0 flex-1"><Text value={name} placeholder={t("프리셋 이름")} autoComplete="off" onChange={(_event: unknown, change: { value: string }) => setName(change.value)} /></div>
              <Button appearance="primary" label={t("저장")} disabled={busy || !name.trim()} onClick={() => void save()} />
            </div>
          </Field>
          <p className="m-0 text-xs text-muted-foreground">{t("대상 로그인은 프로필 이름만 저장합니다. 같은 이름으로 저장하면 덮어씁니다")}</p>
          {error && <Message type="error">{error}</Message>}
        </div>
      </Modal.Body>
      <Modal.Footer><Button appearance="secondary" label={t("닫기")} onClick={onClose} /></Modal.Footer>
    </Modal>
  );
}
