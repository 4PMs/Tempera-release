import { useEffect, useState } from "react";
import { t } from "@/i18n";
import { Button } from "@/components/ui/button";
import { Checkbox, Field } from "@/components/ui/field";
import { toast } from "@/components/ui/sonner";
import { Input, Select } from "@/components/ui/input";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/shadcn/dialog";
import { api } from "../../api/client";
import { ConnectionTest } from "./ConnectionTest";
import { ASSET_LABEL, ASSET_TYPES, DEFAULT_ASSET_TYPE, STAGES, STAGE_LABEL, type Stage } from "./envModel";
import { suggestName } from "./registerModel";

const NAME_FORBIDDEN = /[/\\?#%]/;
const RECON_MODELS: Record<string, string> = { deepseek: "deepseek-chat", ollama: "glm-5.3", openai: "gpt-6.2-sol", anthropic: "claude-sonnet-5-5", litellm: "" };
/** The automatic Assessment is a web test (endpoints, authentication, input handling, rate limits), so only a web app or an API can ask for it. */
const AUTO_RUN_TYPES = ["web-app", "api"];
const MOBILE_DEVICE = /^android-[a-f0-9]{16}$/;
const MOBILE_PACKAGE = /^[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+$/;
/** The marker the server puts on a failure that came after the environment was saved: the environment exists, only the automatic Run did not start. */
const SAVED_ANYWAY = "환경은 등록됐지만";

export function addressProblem(value: string, assetType = "web-app"): boolean {
  const text = value.trim();
  if (!text || /\s/.test(text)) return true;
  if (assetType === "mobile-device") return !MOBILE_DEVICE.test(text);
  if (assetType === "mobile-application") return !MOBILE_PACKAGE.test(text);
  try {
    const url = new URL(text.includes("://") ? text : `http://${text}`);
    return !["http:", "https:"].includes(url.protocol) || !url.hostname || Boolean(url.username || url.password);
  } catch {
    return true;
  }
}

const explain = (reason: unknown) => {
  const text = reason instanceof Error ? reason.message : "";
  if (text.includes("already exists")) return t("같은 이름의 환경이 이미 있습니다.");
  if (text.includes("base_url")) return t("주소는 IP, 호스트 또는 http(s) URL이어야 합니다.");
  if (text.includes("name must")) return t("이름에는 / \\ ? # % 를 쓸 수 없습니다.");
  return t("환경을 등록하지 못했습니다.");
};

/**
 * Registering is a name and where the target is. Everything else about an environment (customer, tags, scope, approval, contacts) is
 * edited on its page, and the rules of engagement are the RoE's: none of that is asked here, so nothing starts from a blank field.
 */
export function RegisterEnvironmentDialog({ open, onOpenChange, onRegistered }: { open: boolean; onOpenChange: (open: boolean) => void; onRegistered: (name: string) => void }) {
  const [name, setName] = useState("");
  const [nameEdited, setNameEdited] = useState(false);
  const [address, setAddress] = useState("");
  const [assetType, setAssetType] = useState<string>(DEFAULT_ASSET_TYPE);
  const [stage, setStage] = useState<Stage>("lab");
  const [autoRun, setAutoRun] = useState(false);
  const [autoRecon, setAutoRecon] = useState(false);
  const [reconProvider, setReconProvider] = useState("deepseek");
  const [reconModel, setReconModel] = useState("deepseek-chat");
  const [reconApiKey, setReconApiKey] = useState("");
  const [keyStatus, setKeyStatus] = useState<Record<string, { has_key: boolean; requires_key: boolean }>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open || !autoRecon) return;
    let active = true;
    void api.getReconKeyStatus().then((status) => { if (active) setKeyStatus(status); }).catch(() => { if (active) setKeyStatus({}); });
    return () => { active = false; };
  }, [open, autoRecon]);

  const kind = ASSET_TYPES.find((item) => item.value === assetType) ?? ASSET_TYPES[0];
  const autoRunAllowed = AUTO_RUN_TYPES.includes(assetType);
  const trimmed = name.trim();
  const nameError = trimmed && (NAME_FORBIDDEN.test(trimmed) || trimmed === "__all__") ? t("이름에는 / \\ ? # % 를 쓸 수 없습니다.") : "";
  const addressError = address.trim() && addressProblem(address, assetType) ? t(assetType === "mobile-device" ? "기기 참조 형식이 올바르지 않습니다." : assetType === "mobile-application" ? "Android 패키지명 형식이 올바르지 않습니다." : "주소 형식이 올바르지 않습니다.") : "";
  const reconAddressError = autoRecon && autoRunAllowed && address.trim() && !(address.trim().toLowerCase().startsWith("http://") || address.trim().toLowerCase().startsWith("https://")) && !/^(?:\d{1,3}\.){3}\d{1,3}$/.test(address.trim()) ? t("자동 recon에는 IP 또는 http(s):// 주소가 필요합니다. 호스트 이름은 http://를 붙이고, 포트는 recon이 찾습니다.") : "";
  const keyRequired = autoRecon && (keyStatus[reconProvider]?.requires_key ?? true) && !keyStatus[reconProvider]?.has_key;
  const ready = Boolean(trimmed) && !nameError && Boolean(address.trim()) && !addressError && !reconAddressError && (!autoRecon || (Boolean(reconModel.trim()) && (!keyRequired || Boolean(reconApiKey)))) && !busy;
  const close = () => {
    setName(""); setNameEdited(false); setAddress(""); setAssetType(DEFAULT_ASSET_TYPE); setStage("lab"); setAutoRun(false); setAutoRecon(false); setReconProvider("deepseek"); setReconModel("deepseek-chat"); setReconApiKey(""); setKeyStatus({}); setError(""); onOpenChange(false);
  };
  const change = (next: boolean) => { if (!busy) (next ? onOpenChange(true) : close()); };
  const typeAddress = (value: string) => { setAddress(value); if (!nameEdited) setName(suggestName(value)); };
  const submit = async () => {
    if (!ready) return;
    setBusy(true); setError("");
    try {
      const created = await api.registerEnvironment({ name: trimmed, base_url: address.trim(), asset_type: assetType, stage, auto_run: autoRun && autoRunAllowed, auto_recon: autoRecon, ...(autoRecon ? { recon_provider: reconProvider, recon_model: reconModel.trim(), ...(reconApiKey ? { recon_api_key: reconApiKey } : {}) } : {}) });
      if (created.recon_job?.id) toast.info(t("자동 recon을 시작했습니다."));
      if (created.run?.run_id) toast.info(t("Assessment Run을 시작했습니다."));
      onRegistered(created.name); close();
    } catch (reason) {
      // The environment was saved and only the automatic Run failed: it is in the list now, and trying again would only say it exists.
      if (reason instanceof Error && reason.message.includes(SAVED_ANYWAY)) {
        toast.error(reason.message);
        onRegistered(trimmed); close();
        return;
      }
      setError(reason instanceof Error && reason.message.toLowerCase().includes("recon") ? reason.message : explain(reason));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={change}>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto p-5 sm:max-w-lg sm:p-6">
        <form className="grid gap-5" onSubmit={(event) => { event.preventDefault(); void submit(); }}>
          <DialogHeader className="gap-3"><DialogTitle>{t("환경 등록")}</DialogTitle></DialogHeader>

          <div className="grid gap-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label={t("자산 유형")}>
                <Select value={assetType} aria-label={t("자산 유형")} onChange={(event) => { setAssetType(event.target.value); if (!AUTO_RUN_TYPES.includes(event.target.value)) { setAutoRun(false); setAutoRecon(false); } }}>
                  {ASSET_TYPES.map((item) => <option key={item.value} value={item.value}>{t(ASSET_LABEL[item.value] ?? item.value)}</option>)}
                </Select>
              </Field>
              <Field label={t("단계")}>
                <Select value={stage} aria-label={t("단계")} onChange={(event) => setStage(event.target.value as Stage)}>{STAGES.map((item) => <option key={item} value={item}>{t(STAGE_LABEL[item])}</option>)}</Select>
              </Field>
            </div>
            {stage === "production" && <p className="m-0 -mt-2 text-xs text-muted-foreground">{t("운영 환경은 승인, 합의된 범위, 비상 연락처가 없으면 Run을 시작할 수 없습니다.")}</p>}
            <Field label={t(kind.address)} required hint={addressError || reconAddressError || undefined}>
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1.5">
                <Input className="w-auto min-w-0 flex-1 font-mono" value={address} maxLength={300} autoFocus placeholder={kind.placeholder} onChange={(event) => typeAddress(event.target.value)} />
                <ConnectionTest inline address={address} assetType={assetType} disabled={Boolean(addressError)} />
              </div>
            </Field>
            <Field label={t("이름")} required hint={nameError || undefined}>
              <Input value={name} maxLength={64} onChange={(event) => { setName(event.target.value); setNameEdited(true); }} />
            </Field>
          </div>

          <fieldset className="m-0 grid gap-3 rounded-lg border border-border p-4">
            <legend className="px-1 text-xs text-muted-foreground">{t("등록 후")}</legend>
            {autoRunAllowed && <div>
              <Checkbox checked={autoRun} disabled={busy} onChange={setAutoRun}>{t("자동 Assessment 실행")}</Checkbox>
              <p className="mb-0 mt-1 pl-6 text-xs text-muted-foreground">{t("등록된 LLM 모델과 승인된 정책으로 이 URL을 바로 점검합니다.")}</p>
            </div>}
            {autoRunAllowed && <div>
              <Checkbox checked={autoRecon} disabled={busy} onChange={(value) => { setAutoRecon(value); if (!value) setReconApiKey(""); }}>{t("자동 recon 사용")}</Checkbox>
              <p className="mb-0 mt-1 pl-6 text-xs text-muted-foreground">{t("입력한 주소의 DNS가 가리키는 단일 IP에서 TCP 포트·서비스 정찰을 시작합니다.")}</p>
            </div>}
            {autoRecon && (
              <div className="grid gap-3 rounded-md bg-muted/50 p-3 sm:grid-cols-2">
                <Field label={t("Recon 모델 제공자")}>
                  <Select value={reconProvider} onChange={(event) => { const provider = event.target.value; setReconProvider(provider); setReconModel(RECON_MODELS[provider] ?? ""); setReconApiKey(""); }}>
                    <option value="deepseek">DeepSeek</option><option value="ollama">Ollama</option><option value="openai">OpenAI</option><option value="anthropic">Anthropic</option><option value="litellm">LiteLLM</option>
                  </Select>
                </Field>
                <Field label={t("Recon 모델")} required={!reconModel.trim()} hint={reconModel.trim() ? undefined : t("선택한 제공자의 모델 ID를 입력하세요.")}>
                  <Input value={reconModel} maxLength={120} onChange={(event) => setReconModel(event.target.value)} />
                </Field>
                {(keyRequired || reconApiKey) && (
                  <Field label={t("Recon API 키")} required className="sm:col-span-2">
                    <Input type="password" autoComplete="new-password" value={reconApiKey} maxLength={4096} spellCheck={false} onChange={(event) => setReconApiKey(event.target.value)} />
                  </Field>
                )}
              </div>
            )}
          </fieldset>

          {error && <p role="alert" className="m-0 text-sm text-destructive">{error}</p>}
          <DialogFooter className="mt-1">
            <Button type="button" variant="outline" disabled={busy} onClick={() => change(false)}>{t("취소")}</Button>
            <Button type="submit" disabled={!ready}>{t("등록")}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
