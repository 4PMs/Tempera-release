import { useEffect, useState } from "react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Check } from "@/components/ui/icons";
import { Button } from "@/components/ui/button";
import { Checkbox, Field } from "@/components/ui/field";
import { toast } from "@/components/ui/sonner";
import { Input, Select, Textarea } from "@/components/ui/input";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/shadcn/dialog";
import { api } from "../../api/client";
import { ConnectionTest } from "./ConnectionTest";
import { ASSET_LABEL, ASSET_TYPES, DEFAULT_ASSET_TYPE, STAGES, STAGE_LABEL, type Stage } from "./envModel";

const NAME_FORBIDDEN = /[/\\?#%]/;
const RECON_MODELS: Record<string, string> = { deepseek: "deepseek-chat", ollama: "glm-5.3", openai: "gpt-6.2-sol", anthropic: "claude-sonnet-5-5", litellm: "" };

export function addressProblem(value: string): boolean {
  const text = value.trim();
  if (!text || /\s/.test(text)) return true;
  try {
    const url = new URL(text.includes("://") ? text : `http://${text}`);
    return !["http:", "https:"].includes(url.protocol) || !url.hostname || Boolean(url.username || url.password);
  } catch {
    return true;
  }
}

/** The marker the server puts on a failure that came after the environment was saved: the environment exists, only the automatic Run did not start. */
const SAVED_ANYWAY = "환경은 등록됐지만";
/** The automatic Assessment is a web test (endpoints, authentication, input handling, rate limits), so only a web app or an API can ask for it. */
const AUTO_RUN_TYPES = ["web-app", "api"];
const MAX_EXCLUDED = 64;
const MAX_TAGS = 32;
const listOf = (text: string, hash = false) => [...new Set(text.split(/[\n,]/).map((item) => (hash ? item.trim().replace(/^#/, "") : item.trim())).filter(Boolean))];

const explain = (reason: unknown) => {
  const text = reason instanceof Error ? reason.message : "";
  const detail = (reason as { detail?: { error?: string; entries?: string[] } } | null)?.detail;
  if (detail?.error === "invalid_ports") return `${t("포트 형식이 올바르지 않습니다")} (80,443,8000-8100)`;
  if (detail?.error === "invalid_scope_entries") return `${t("주소, CIDR, 범위, 호스트 이름이 아닌 항목이 있습니다")}: ${(detail.entries ?? []).join(", ")}`;
  if (text.includes("already exists")) return "같은 이름의 환경이 이미 있습니다.";
  if (text.includes("base_url")) return "주소는 IP, 호스트 또는 http(s) URL이어야 합니다.";
  if (text.includes("name must")) return "이름에는 / \\ ? # %를 사용할 수 없습니다.";
  return "환경을 등록하지 못했습니다.";
};

/** What is asked at each step. Only the first is required: the name and where the target is. The rest has a sensible default and can be filled in later on the detail page. */
const STEPS = [{ label: "대상", optional: false }, { label: "분류", optional: true }, { label: "세부", optional: true }] as const;

function Steps({ current, autoRecon }: { current: number; autoRecon: boolean }) {
  return (
    <ol className="m-0 flex list-none items-center gap-2 p-0" aria-label={t("등록 단계")}>
      {STEPS.map((step, index) => {
        const done = index < current;
        const active = index === current;
        return (
          <li key={step.label} className="flex items-center gap-2" aria-current={active ? "step" : undefined}>
            {index > 0 && <span className={cn("h-px w-6", done || active ? "bg-primary" : "bg-border")} aria-hidden />}
            <span className={cn("grid size-6 place-items-center rounded-full text-xs font-medium tabular-nums", active ? "bg-primary text-primary-foreground" : done ? "bg-primary/15 text-primary" : "bg-muted text-muted-foreground")}>
              {done ? <Check className="size-3.5" aria-hidden /> : index + 1}
            </span>
            <span className={cn("text-sm", active ? "font-medium text-foreground" : "text-muted-foreground")}>{t(step.label)}</span>
            {step.optional && !(autoRecon && index === 2) && <span className="text-xs text-muted-foreground">{t("(선택)")}</span>}
          </li>
        );
      })}
    </ol>
  );
}

export function RegisterEnvironmentDialog({ open, onOpenChange, onRegistered }: { open: boolean; onOpenChange: (open: boolean) => void; onRegistered: (name: string) => void }) {
  const [step, setStep] = useState(0);
  const [name, setName] = useState("");
  const [address, setAddress] = useState("");
  const [description, setDescription] = useState("");
  const [excludedHosts, setExcludedHosts] = useState("");
  const [tenant, setTenant] = useState("");
  const [assetType, setAssetType] = useState<string>(DEFAULT_ASSET_TYPE);
  const [stage, setStage] = useState<Stage>("lab");
  const [tags, setTags] = useState("");
  const [contactName, setContactName] = useState("");
  const [contactEmail, setContactEmail] = useState("");
  const [contactPhone, setContactPhone] = useState("");
  const [allowedHosts, setAllowedHosts] = useState("");
  const [allowedPorts, setAllowedPorts] = useState("");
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

  const autoRunAllowed = AUTO_RUN_TYPES.includes(assetType);
  const kind = ASSET_TYPES.find((item) => item.value === assetType) ?? ASSET_TYPES[0];
  const trimmed = name.trim();
  const nameError = trimmed && (NAME_FORBIDDEN.test(trimmed) || trimmed === "__all__") ? "이름에는 / \\ ? # %를 사용할 수 없습니다." : "";
  const addressError = address.trim() && addressProblem(address) ? "주소 형식이 올바르지 않습니다." : "";
  const reconAddressError = autoRecon && address.trim() && !(address.trim().toLowerCase().startsWith("http://") || address.trim().toLowerCase().startsWith("https://")) && !/^(?:\d{1,3}\.){3}\d{1,3}$/.test(address.trim()) ? t("자동 recon에는 IP 또는 http(s):// 주소가 필요합니다. 호스트 이름은 http://를 붙이고, 포트는 recon이 찾습니다.") : "";
  const excludedList = listOf(excludedHosts);
  const allowedList = listOf(allowedHosts);
  const emailError = contactEmail.trim() && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(contactEmail.trim()) ? t("이메일 형식이 올바르지 않습니다.") : "";
  const tagList = listOf(tags, true);
  const excludedError = excludedList.length > MAX_EXCLUDED ? t("제외 대상은 최대 {n}개입니다.", { n: MAX_EXCLUDED }) : "";
  const tagsError = tagList.length > MAX_TAGS ? t("태그는 최대 {n}개입니다.", { n: MAX_TAGS }) : "";
  const keyRequired = autoRecon && (keyStatus[reconProvider]?.requires_key ?? true) && !keyStatus[reconProvider]?.has_key;
  const ready = Boolean(trimmed) && !nameError && Boolean(address.trim()) && !addressError && !reconAddressError && !excludedError && !tagsError && !emailError && (!autoRecon || (step < 2 || Boolean(reconModel.trim()) && (!keyRequired || Boolean(reconApiKey)))) && !busy;
  const last = step === STEPS.length - 1;
  const close = () => {
    setStep(0); setName(""); setAddress(""); setDescription(""); setExcludedHosts(""); setTenant(""); setAssetType(DEFAULT_ASSET_TYPE); setStage("lab"); setTags(""); setContactName(""); setContactEmail(""); setContactPhone(""); setAllowedHosts(""); setAllowedPorts(""); setAutoRun(false); setAutoRecon(false); setReconProvider("deepseek"); setReconModel("deepseek-chat"); setReconApiKey(""); setKeyStatus({}); setError(""); onOpenChange(false);
  };
  const change = (next: boolean) => { if (!busy) (next ? onOpenChange(true) : close()); };
  const submit = async () => {
    if (!ready) return;
    setBusy(true); setError("");
    try {
      const excluded = excludedList;
      const contact = contactName.trim() || contactEmail.trim() || contactPhone.trim() ? { name: contactName.trim(), role: "", email: contactEmail.trim(), phone: contactPhone.trim() } : null;
      const normalizedTags = tagList;
      const created = await api.registerEnvironment({ name: trimmed, base_url: address.trim(), description: description.trim() || undefined, excluded_hosts: excluded, ...(contact ? { contacts: [contact] } : {}), ...(allowedList.length || allowedPorts.trim() ? { scope: { allowed: allowedList, ports: allowedPorts.trim() } } : {}), tenant: tenant.trim() || undefined, asset_type: assetType, tags: normalizedTags, stage, auto_run: autoRun && autoRunAllowed, auto_recon: autoRecon, ...(autoRecon ? { recon_provider: reconProvider, recon_model: reconModel.trim(), ...(reconApiKey ? { recon_api_key: reconApiKey } : {}) } : {}) });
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
      // What went wrong is in the name or the address: take the person back to the step that has them.
      const detail = (reason as { detail?: { error?: string } } | null)?.detail;
      setStep(detail?.error === "invalid_scope_entries" || detail?.error === "invalid_ports" || (reason instanceof Error && reason.message.toLowerCase().includes("recon")) ? 2 : 0);
      setError(reason instanceof Error && reason.message.toLowerCase().includes("recon") ? reason.message : explain(reason));
    } finally {
      setBusy(false);
    }
  };
  const next = () => { if (ready) setStep((current) => Math.min(current + 1, STEPS.length - 1)); };

  return (
    <Dialog open={open} onOpenChange={change}>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto p-5 sm:max-w-lg sm:p-6">
        <form className="grid gap-5" onSubmit={(event) => { event.preventDefault(); if (last) void submit(); else next(); }}>
          <DialogHeader className="gap-3"><DialogTitle>{t("환경 등록")}</DialogTitle><Steps current={step} autoRecon={autoRecon} /></DialogHeader>

          {step === 0 && (
            <div className="grid gap-3">
              <Field label={t("이름")} required hint={nameError || undefined}>
                <Input value={name} maxLength={64} autoFocus placeholder="acme-staging" onChange={(event) => setName(event.target.value)} />
              </Field>
              <Field label={t("자산 유형")}>
                <Select value={assetType} aria-label={t("자산 유형")} onChange={(event) => { setAssetType(event.target.value); if (!AUTO_RUN_TYPES.includes(event.target.value)) setAutoRun(false); }}>
                  {ASSET_TYPES.map((item) => <option key={item.value} value={item.value}>{t(ASSET_LABEL[item.value] ?? item.value)}</option>)}
                </Select>
              </Field>
              <Field label={t(kind.address)} required hint={addressError || reconAddressError || undefined}>
                <div className="flex flex-wrap items-start gap-2">
                  <Input className="w-auto min-w-0 flex-1 font-mono" value={address} maxLength={300} placeholder={kind.placeholder} onChange={(event) => setAddress(event.target.value)} />
                  <ConnectionTest address={address} disabled={Boolean(addressError)} />
                </div>
              </Field>
            </div>
          )}

          {step === 1 && (
            <div className="grid gap-3">
              <Field label={t("단계")} hint={stage === "production" ? t("운영 환경은 승인, 합의된 범위, 비상 연락처가 없으면 Run을 시작할 수 없습니다.") : undefined}>
                <Select value={stage} aria-label={t("단계")} onChange={(event) => setStage(event.target.value as Stage)}>{STAGES.map((item) => <option key={item} value={item}>{t(STAGE_LABEL[item])}</option>)}</Select>
              </Field>
              <Field label={t("고객 / 테넌트")}>
                <Input value={tenant} maxLength={120} placeholder="Acme Corp" onChange={(event) => setTenant(event.target.value)} />
              </Field>
              <Field label={t("비상 연락처")} hint={emailError || undefined}>
                <div className="grid gap-2 sm:grid-cols-3">
                  <Input aria-label={t("이름")} value={contactName} maxLength={120} placeholder={t("이름")} onChange={(event) => setContactName(event.target.value)} />
                  <Input aria-label={t("이메일")} type="email" value={contactEmail} maxLength={200} placeholder="name@acme.com" onChange={(event) => setContactEmail(event.target.value)} />
                  <Input aria-label={t("전화")} value={contactPhone} maxLength={60} placeholder={t("전화")} onChange={(event) => setContactPhone(event.target.value)} />
                </div>
              </Field>
            </div>
          )}

          {step === 2 && (
            <div className="grid gap-3">
              <Field label={t("설명")}><Input value={description} maxLength={500} autoFocus onChange={(event) => setDescription(event.target.value)} /></Field>
              <Field label={t("태그")} hint={tagsError || undefined}><Input value={tags} maxLength={500} placeholder="production, critical" onChange={(event) => setTags(event.target.value)} /></Field>
              <Field label={t("허용 대상")} hint={t("비우면 이 주소 전체. 주소, CIDR, 범위, 호스트 이름, *.도메인. 줄마다 하나")}>
                <Textarea className="font-mono" rows={2} maxLength={2000} value={allowedHosts} placeholder="10.20.30.0/24, *.acme.com" onChange={(event) => setAllowedHosts(event.target.value)} />
              </Field>
              <Field label={t("허용 포트")} hint={t("비우면 제한 없음")}>
                <Input className="font-mono" value={allowedPorts} maxLength={200} placeholder="80,443,8000-8100" onChange={(event) => setAllowedPorts(event.target.value)} />
              </Field>
              <Field label={t("제외 대상")} hint={excludedError || undefined}>
                <Textarea className="font-mono" rows={2} maxLength={2000} value={excludedHosts} placeholder="10.20.30.50, 10.20.31.0/24" onChange={(event) => setExcludedHosts(event.target.value)} />
              </Field>
            </div>
          )}

          {step === 2 && autoRecon && (
            <div className="grid gap-3 border-t border-border pt-4">
              <Field label={t("Recon 모델 제공자")} required>
                <Select value={reconProvider} onChange={(event) => { const provider = event.target.value; setReconProvider(provider); setReconModel(RECON_MODELS[provider] ?? ""); setReconApiKey(""); }}>
                  <option value="deepseek">DeepSeek</option><option value="ollama">Ollama</option><option value="openai">OpenAI</option><option value="anthropic">Anthropic</option><option value="litellm">LiteLLM</option>
                </Select>
              </Field>
              <Field label={t("Recon 모델")} required hint={t("선택한 제공자의 모델 ID를 입력하세요.")}>
                <Input value={reconModel} maxLength={120} placeholder="deepseek-chat" onChange={(event) => setReconModel(event.target.value)} />
              </Field>
              <Field label={t("Recon API 키")} required={keyRequired} hint={t(keyStatus[reconProvider]?.has_key ? "등록된 키가 있습니다. 비워두면 유지하고 새 키를 입력하면 교체합니다." : keyStatus[reconProvider]?.requires_key === false ? "로컬 모델 서버는 키 없이 사용할 수 있습니다." : "키는 암호화해 저장하며 다시 표시하지 않습니다.")}>
                <Input type="password" autoComplete="new-password" value={reconApiKey} maxLength={4096} spellCheck={false} onChange={(event) => setReconApiKey(event.target.value)} />
              </Field>
            </div>
          )}

          <div className="border-t border-border pt-4">
            {autoRunAllowed && <>
              <Checkbox checked={autoRun} disabled={busy} onChange={setAutoRun}>{t("등록 후 자동 Assessment 실행")}</Checkbox>
              <p className="mb-2 mt-1 text-xs text-muted-foreground">{t("활성화하면 현재 등록된 LLM 모델과 승인된 정책으로 이 URL을 즉시 점검합니다.")}</p>
            </>}
            <Checkbox checked={autoRecon} disabled={busy} onChange={(value) => { setAutoRecon(value); if (!value) setReconApiKey(""); }}>{t("자동 recon 사용")}</Checkbox>
            {autoRecon && step < 2 && <p className="mb-0 mt-1 text-xs text-muted-foreground">{t("recon 모델과 API 키는 마지막 단계에서 입력합니다.")}</p>}
            <p className="mb-0 mt-1 text-xs text-muted-foreground">{t("동의하면 입력한 IP 또는 URL의 DNS에서 확인한 단일 IP에 TCP 포트·서비스 정찰을 시작합니다.")}</p>
          </div>

          {error && <p role="alert" className="m-0 text-sm text-destructive">{error}</p>}
          <DialogFooter className="mt-1">
            {step === 0 ? <Button type="button" variant="outline" disabled={busy} onClick={() => change(false)}>{t("취소")}</Button> : <Button type="button" variant="outline" disabled={busy} onClick={() => setStep((current) => current - 1)}>{t("이전")}</Button>}
            {step === 1 && !autoRecon && <Button type="button" variant="outline" disabled={!ready} onClick={() => void submit()}>{t("건너뛰고 등록")}</Button>}
            {last ? <Button type="submit" disabled={!ready}>{t("등록")}</Button> : <Button type="submit" disabled={!ready}>{t("다음")}</Button>}
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
