import { useEffect, useRef, useState } from "react";
import { api } from "@/api/client";
import { t } from "@/i18n";
import { Checkbox, Field } from "@/components/ui/field";
import { Button, Message, Modal, Select, Text } from "@/components/ui/kit";
import { ModelProviderManager } from "./ModelProviderManager";
import { PROVIDER_PRESETS, baseUrlProblem, providerIdFrom } from "./modelProviderPresets";
import type { useRunForm } from "./useRunForm";

type Form = ReturnType<typeof useRunForm>;
const NEW = "__new__";

/**
 * Adding a model that is not in the list, in one dialog (as Open WebUI adds a connection and pentagi picks a provider before the model): the
 * provider first, where a new one starts from a known address, then the model's name. The provider's key is never typed here; it is set on the
 * server, and the provider's row says which variable once it exists.
 */
export function AddModelDialog({ form, open, onClose }: { form: Form; open: boolean; onClose: () => void }) {
  const returnFocus = useRef<null>(null);
  const [provider, setProvider] = useState("");
  const [model, setModel] = useState("");
  const [preset, setPreset] = useState("");
  const [label, setLabel] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [id, setId] = useState("");
  const [jsonMode, setJsonMode] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => { if (open) { setError(""); setModel(""); } }, [open]);

  const creating = provider === NEW;
  const providerId = id.trim() || providerIdFrom(label || baseUrl);
  const taken = creating && form.providerInfos.some((item) => item.id === providerId);
  const urlBad = baseUrlProblem(baseUrl) !== "";
  const chosen = form.providerInfos.find((item) => item.id === provider);
  const ready = model.trim() !== "" && (!creating || (baseUrl.trim() !== "" && !urlBad && providerId !== "" && !taken));

  const applyPreset = (key: string) => {
    setPreset(key);
    const found = PROVIDER_PRESETS.find((item) => item.id === key);
    if (found) { setLabel(found.label); setBaseUrl(found.baseUrl); setId(found.id); }
  };
  const add = async () => {
    if (!ready || busy) return;
    setBusy(true); setError("");
    try {
      let target = provider;
      if (creating) {
        await api.createModelProvider({ id: providerId, label: label.trim() || providerId, base_url: baseUrl.trim(), json_mode: jsonMode });
        target = providerId;
      }
      if (await form.addCustomModel(model, target)) {
        setProvider(creating ? providerId : provider);
        form.refreshRegistry();
        onClose();
      } else setError(form.registryError || t("모델을 등록하지 못했습니다."));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : t("프로바이더를 등록하지 못했습니다."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal open={open} returnFocus={returnFocus} onRequestClose={onClose} style={{ width: 520 }}>
      <Modal.Header title={t("모델 추가")} onRequestClose={onClose} />
      <Modal.Body>
        <div className="flex flex-col gap-5">
          <Field label={t("프로바이더")}>
            <Select value={provider} onChange={(_event: unknown, change: { value?: string | number | boolean }) => setProvider(String(change.value ?? ""))}>
              <Select.Option value="" label={t("자동 (이번 실행에만 사용)")} />
              {form.providerInfos.map((item) => <Select.Option key={item.id} value={item.id} label={item.label} />)}
              <Select.Option value={NEW} label={t("+ 새 프로바이더 연결")} />
            </Select>
          </Field>

          {chosen && !chosen.key_configured && chosen.api_key_env && (
            <p className="m-0 -mt-2 text-xs text-muted-foreground">{t("키가 필요하면 서버 환경변수 {name}에 설정하세요.", { name: chosen.api_key_env })}</p>
          )}

          {creating && (
            <div className="flex flex-col gap-4 rounded-lg bg-muted/40 p-4">
              <Field label={t("자주 쓰는 서비스")}>
                <Select value={preset} onChange={(_event: unknown, change: { value?: string | number | boolean }) => applyPreset(String(change.value ?? ""))}>
                  <Select.Option value="" label={t("직접 입력")} />
                  {PROVIDER_PRESETS.map((item) => <Select.Option key={item.id} value={item.id} label={item.label} />)}
                </Select>
              </Field>
              <Field label={t("기본 URL")} required hint={urlBad ? t("http:// 또는 https://로 시작하는 주소를 적으세요") : t("OpenAI 호환 서버 주소, /chat/completions 앞까지")}>
                <Text value={baseUrl} placeholder="https://openrouter.ai/api/v1" onChange={(_event: unknown, change: { value: string }) => setBaseUrl(change.value)} />
              </Field>
              <Field label={t("이름")} hint={taken ? t("이미 있는 프로바이더입니다. 위에서 고르세요") : providerId ? `ID · ${providerId}` : undefined}>
                <Text value={label} placeholder="OpenRouter" onChange={(_event: unknown, change: { value: string }) => { setLabel(change.value); if (!preset) setId(""); }} />
              </Field>
              <details className="text-sm">
                <summary className="cursor-pointer text-muted-foreground">{t("고급")}</summary>
                <div className="mt-3 flex flex-col gap-3">
                  <Field label={t("프로바이더 ID")} hint={t("영문 소문자·숫자·_ - 만, 최대 32자")}>
                    <Text value={id} placeholder={providerId || "openrouter"} onChange={(_event: unknown, change: { value: string }) => setId(change.value.toLowerCase())} />
                  </Field>
                  <Checkbox checked={jsonMode} onChange={setJsonMode}>{t("JSON 응답 형식을 요청 (response_format)")}</Checkbox>
                </div>
              </details>
              <p className="m-0 text-xs text-muted-foreground">{t("API 키는 여기서 입력하지 않습니다. 서버 환경변수로 설정하며, 등록하면 필요한 변수 이름이 프로바이더 목록에 나옵니다")}</p>
            </div>
          )}

          <Field label={t("모델 이름")} required>
            <Text value={model} placeholder={t("예: qwen2.5:3b")} autoComplete="off" onChange={(_event: unknown, change: { value: string }) => setModel(change.value)} onKeyDown={(event: React.KeyboardEvent) => { if (event.key === "Enter") { event.preventDefault(); void add(); } }} />
          </Field>

          {error && <Message type="error">{error}</Message>}

          {form.providerInfos.some((item) => !item.builtin) && (
            <details className="border-t border-border pt-3 text-sm">
              <summary className="cursor-pointer text-muted-foreground">{t("등록한 프로바이더 관리")}</summary>
              <div className="mt-3"><ModelProviderManager providers={form.providerInfos} onChanged={form.refreshRegistry} listOnly /></div>
            </details>
          )}
        </div>
      </Modal.Body>
      <Modal.Footer>
        <Button appearance="secondary" label={t("취소")} onClick={onClose} />
        <Button appearance="primary" label={t("추가")} disabled={!ready || busy} onClick={() => void add()} />
      </Modal.Footer>
    </Modal>
  );
}
