import { t } from "@/i18n";
import { useState } from "react";
import { Trash2 } from "@/components/ui/icons";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox, Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { confirm } from "@/components/ui/confirm";
import { toast } from "@/components/ui/sonner";
import { api } from "../../api/client";
import { Hint } from "@/components/ui/hint";

export type ProviderInfo = {
  id: string;
  label: string;
  builtin: boolean;
  base_url?: string;
  api_key_env?: string;
  key_configured?: boolean;
  json_mode?: boolean;
};

const ID_PATTERN = /^[a-z0-9][a-z0-9_-]{0,31}$/;

/** Register OpenAI-compatible endpoints as extra model providers. Keys stay in the server environment. */
export function ModelProviderManager({ providers, onChanged, listOnly = false }: { providers: ProviderInfo[]; onChanged: () => void; listOnly?: boolean }) {
  const [id, setId] = useState("");
  const [label, setLabel] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [jsonMode, setJsonMode] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const custom = providers.filter((provider) => !provider.builtin);
  const normalized = id.trim().toLowerCase();
  const idError = normalized && !ID_PATTERN.test(normalized) ? t("영문 소문자·숫자·_ - 만, 최대 32자") : "";

  const add = async () => {
    if (!normalized || idError || !baseUrl.trim() || busy) return;
    setBusy(true);
    setError("");
    try {
      await api.createModelProvider({ id: normalized, label: label.trim(), base_url: baseUrl.trim(), json_mode: jsonMode });
      setId("");
      setLabel("");
      setBaseUrl("");
      setJsonMode(true);
      onChanged();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("프로바이더를 등록하지 못했습니다."));
    } finally {
      setBusy(false);
    }
  };
  const remove = async (provider: ProviderInfo) => {
    if (!(await confirm({ title: t("{name} 프로바이더를 삭제할까요?", { name: provider.label }), description: t("이 프로바이더로 등록한 모델도 함께 삭제됩니다."), confirmLabel: t("삭제"), destructive: true }))) return;
    setError("");
    try {
      await api.deleteModelProvider(provider.id);
      toast.success(t("{name} 프로바이더를 삭제했습니다.", { name: provider.label }));
      onChanged();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("프로바이더를 삭제하지 못했습니다."));
    }
  };

  // Always rendered inside Config's already-bordered "add model" box, so this stays an
  // unboxed section (a top divider) rather than nesting a second card inside the first.
  return (
    <div className={listOnly ? "flex flex-col gap-3" : "flex flex-col gap-3 border-t border-border pt-3"}>
      {custom.length > 0 && (
        <ul className="m-0 flex list-none flex-col divide-y divide-border/60 p-0">
          {custom.map((provider) => (
            <li key={provider.id} className="flex items-start gap-3 py-2.5 first:pt-0">
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-medium">{provider.label}</span>
                  <code className="rounded bg-secondary px-1.5 py-0.5 text-xs">{provider.id}</code>
                  <Badge tone={provider.key_configured ? "success" : "warning"}>{provider.key_configured ? t("API 키 설정됨") : t("API 키 없음")}</Badge>
                </div>
                <p className="m-0 mt-0.5 truncate text-xs text-muted-foreground" title={provider.base_url}>{provider.base_url}</p>
                {!provider.key_configured && provider.api_key_env && (
                  <p className="m-0 mt-0.5 text-xs text-muted-foreground">{t("키가 필요하면 서버 환경변수 {name}에 설정하세요.", { name: provider.api_key_env })}</p>
                )}
              </div>
              <Hint label={t("삭제")}><Button type="button" variant="ghost" size="icon" className="size-8 text-muted-foreground hover:text-destructive" aria-label={t("{name} 프로바이더 삭제", { name: provider.label })} onClick={() => void remove(provider)}>
                <Trash2 />
              </Button></Hint>
            </li>
          ))}
        </ul>
      )}
      {!listOnly && (
        <>
<div className="grid gap-3 sm:grid-cols-2">
        <Field label={t("프로바이더 ID")} hint={idError || t("예: openrouter. 키 환경변수 이름에 쓰입니다.")}>
          <Input className="font-mono" value={id} placeholder="openrouter" onChange={(event) => setId(event.target.value)} />
        </Field>
        <Field label={t("표시 이름 (선택)")}>
          <Input value={label} placeholder="OpenRouter" onChange={(event) => setLabel(event.target.value)} />
        </Field>
        <Field label={t("기본 URL")} hint={t("OpenAI 호환 서버의 주소입니다. /chat/completions 앞까지 적습니다.")} className="sm:col-span-2">
          <Input value={baseUrl} placeholder="https://openrouter.ai/api/v1" onChange={(event) => setBaseUrl(event.target.value)} />
        </Field>
      </div>
      <Checkbox checked={jsonMode} onChange={setJsonMode}>{t("JSON 응답 형식을 요청 (response_format)")}</Checkbox>
      <div className="flex items-center justify-between gap-3">
        <small className="text-xs text-muted-foreground">
          {error ? <span role="alert" className="text-destructive">{error}</span> : t("API 키는 저장하지 않습니다. 서버 환경변수 TEMPERA_PROVIDER_KEY_<ID>로 설정합니다. 컨테이너 모드에서는 쓸 수 없습니다.")}
        </small>
        <Button type="button" size="sm" disabled={!normalized || Boolean(idError) || !baseUrl.trim() || busy} onClick={() => void add()}>{t("등록")}</Button>
      </div>
        </>
      )}
    </div>
  );
}
