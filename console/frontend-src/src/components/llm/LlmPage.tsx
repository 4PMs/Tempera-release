import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { RefreshCw, Trash2 } from "lucide-react";
import { api, type LlmProfile } from "@/api/client";
import { t } from "@/i18n";
import { Button, Search, Select as KitSelect, WaitSpinner, Message } from "@/components/ui/kit";
import { Blankslate } from "@/components/ui/blankslate";
import { Field } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { Sheet } from "@/components/ui/sheet";
import { confirm } from "@/components/ui/confirm";
import { PAGE_BODY, SEARCH_WIDTH, Toolbar, listCount } from "../layout/PageHeader";

const PROVIDERS: Array<[string, string]> = [
  ["deepseek", "DeepSeek"], ["gemini", "Google Gemini"], ["openai", "OpenAI"], ["openai-responses", "OpenAI Responses"], ["openai-compatible", "OpenAI-compatible"],
  ["anthropic", "Anthropic"], ["ollama", "Ollama"], ["bedrock-gateway", "Bedrock gateway"],
];
const BASE_HINTS: Record<string, string> = {
  deepseek: "https://api.deepseek.com/v1",
  gemini: "https://generativelanguage.googleapis.com/v1beta/openai",
  openai: "https://api.openai.com/v1",
  ollama: "http://host.docker.internal:11434",
};
// One provider id, two servers. Ollama and Ollama Cloud speak the same native API, so the
// base URL decides which one a model talks to; the presets only make that choice visible.
// The Console runs in a container, so a local Ollama on the operator's machine is reached at
// host.docker.internal, not 127.0.0.1 (which would be the container itself).
const OLLAMA_PRESETS: Array<[string, string]> = [
  ["Ollama (local)", "http://host.docker.internal:11434"],
  ["Ollama Cloud", "https://ollama.com"],
];
const providerName = (id: string) => PROVIDERS.find(([value]) => value === id)?.[1] ?? id;

// The same logo set the rest of the console uses (/model-logos). The model and endpoint decide first: a DeepSeek model behind an OpenAI-compatible provider is still DeepSeek.
const LOGOS: Array<[RegExp, string]> = [[/deepseek/i, "deepseek"], [/claude|anthropic/i, "claude"], [/gemini|google/i, "gemini"], [/ollama/i, "ollama"], [/glm|zhipu/i, "zhipu"], [/^(gpt|chatgpt|codex|o[134](-|$))|openai/i, "openai"]];
const logoFor = (profile: LlmProfile) => {
  for (const text of [`${profile.model} ${profile.base_url ?? ""}`, profile.provider ?? ""]) {
    const hit = LOGOS.find(([pattern]) => pattern.test(text));
    if (hit) return hit[1];
  }
  return null;
};

/** The registered models: which one Runs use, which key is stored, and the sheet to add or change one. */
export function LlmPage() {
  const [profiles, setProfiles] = useState<LlmProfile[]>([]);
  const [activeModel, setActiveModel] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [provider, setProvider] = useState("all");
  const [editing, setEditing] = useState<LlmProfile | "new" | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [list, active] = await Promise.all([api.llmProviders(), api.activeProvider().catch(() => ({ model: "" }))]);
      setProfiles(Array.isArray(list) ? list : []);
      setActiveModel(active?.model ?? "");
      setError("");
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : t("모델 목록을 불러오지 못했습니다"));
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return profiles.filter((item) => (provider === "all" || item.provider === provider) && (!q || `${item.model} ${item.provider} ${item.base_url ?? ""}`.toLowerCase().includes(q)));
  }, [profiles, query, provider]);

  const activate = async (item: LlmProfile) => {
    try { await api.activateLlmProvider(item.id); toast(t("{model} 모델을 사용합니다", { model: item.model })); await load(); }
    catch (failure) { toast(failure instanceof Error ? failure.message : t("사용 지정하지 못했습니다")); }
  };
  const remove = async (item: LlmProfile) => {
    if (!(await confirm({ title: t("모델 삭제"), description: t("{model} 모델을 삭제할까요?", { model: item.model }), confirmLabel: t("삭제"), destructive: true }))) return;
    try { await api.deleteLlmProvider(item.id); toast(t("모델을 삭제했습니다")); await load(); }
    catch (failure) { toast(failure instanceof Error ? failure.message : t("삭제하지 못했습니다")); }
  };

  return (
    <main data-llm-page className="min-h-0 min-w-0 flex-1 overflow-y-auto" aria-label={t("LLM 모델")}>
      <div className={`${PAGE_BODY} gap-3`}>
        <Toolbar
          count={profiles.length ? listCount(shown.length, profiles.length) : undefined}
          actions={<>
            <Button appearance="subtle" aria-label={t("새로 고침")} title={t("새로 고침")} disabled={loading} onClick={() => void load()}><RefreshCw className="size-4" strokeWidth={1.5} aria-hidden /></Button>
            <Button appearance="primary" label={t("모델 추가")} onClick={() => setEditing("new")} />
          </>}
        >
          <Search inline value={query} onChange={(_event: unknown, change: { value: string }) => setQuery(change.value)} placeholder={t("모델 검색")} style={{ width: SEARCH_WIDTH, flex: "none" }} />
          <KitSelect inline value={provider} aria-label={t("Provider")} onChange={(_event: unknown, change: { value?: string | number | boolean }) => setProvider(String(change.value))} style={{ width: 170, flex: "none" }}>
            <KitSelect.Option value="all" label={t("모든 Provider")} />
            {PROVIDERS.map(([value, label]) => <KitSelect.Option key={value} value={value} label={label} />)}
          </KitSelect>
        </Toolbar>

        {error ? <Message type="error">{error}</Message>
          : loading && !profiles.length ? <WaitSpinner size="large" />
          : !profiles.length ? <Blankslate title={t("등록된 모델이 없습니다")} description={t("모델을 추가하면 이후 모든 Run에서 쓸 수 있습니다.")} />
          : !shown.length ? <Blankslate title={t("조건에 맞는 모델이 없습니다")} />
          : (
            <div className="grid gap-3" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(18rem, 1fr))" }}>
              {shown.map((item) => {
                const active = item.model === activeModel;
                const logo = logoFor(item);
                return (
                  <article key={item.id} className={`flex flex-col gap-3 rounded-lg border bg-card p-4 transition-colors hover:bg-accent/40 ${active ? "border-primary/60 ring-1 ring-primary/30" : "border-border"}`}>
                    <button type="button" onClick={() => setEditing(item)} aria-label={t("{model} 편집", { model: item.model })} className="flex min-w-0 items-center gap-3 border-0 bg-transparent p-0 text-left shadow-none">
                      <span className="grid size-10 shrink-0 place-items-center overflow-hidden rounded-lg bg-muted" aria-hidden>{logo && <img src={`/model-logos/${logo}.png`} alt="" width={24} height={24} className={logo === "openai" ? "dark:invert" : undefined} />}</span>
                      <span className="min-w-0">
                        <span className="block truncate text-sm font-semibold">{item.model}</span>
                        <span className="block truncate text-xs text-muted-foreground">{providerName(item.provider)}</span>
                      </span>
                    </button>
                    {item.base_url && <p className="m-0 truncate font-mono text-xs text-muted-foreground" title={item.base_url}>{item.base_url}</p>}
                    <div className="mt-auto flex items-center gap-3 text-xs">
                      <span className="inline-flex items-center gap-1.5 whitespace-nowrap font-medium"><i aria-hidden className={`size-1.5 rounded-full ${active ? "bg-primary" : "bg-muted-foreground/40"}`} />{active ? t("사용 중") : t("대기")}</span>
                      <span className={item.has_key ? "text-muted-foreground" : "text-destructive"}>{item.has_key ? t("키 등록됨") : t("키 없음")}</span>
                      <span className="ml-auto inline-flex items-center gap-1.5">
                        {!active && <Button appearance="secondary" label={t("사용 지정")} onClick={() => void activate(item)} />}
                        <Button appearance="subtle" aria-label={t("{model} 삭제", { model: item.model })} title={active ? t("사용 중인 모델은 삭제할 수 없습니다") : t("삭제")} disabled={active} onClick={() => void remove(item)}><Trash2 className="size-4" strokeWidth={1.5} aria-hidden /></Button>
                      </span>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
      </div>
      {editing && <ModelSheet profile={editing === "new" ? null : editing} isActive={editing !== "new" && editing.model === activeModel} onClose={() => setEditing(null)} onSaved={async (added) => { setEditing(null); toast(added ? t("모델을 추가했습니다") : t("모델을 저장했습니다")); await load(); }} />}
    </main>
  );
}

function ModelSheet({ profile, isActive, onClose, onSaved }: { profile: LlmProfile | null; isActive: boolean; onClose: () => void; onSaved: (added: boolean) => void | Promise<void> }) {
  const [provider, setProvider] = useState(profile?.provider || "deepseek");
  const [model, setModel] = useState(profile?.model ?? "");
  const [baseUrl, setBaseUrl] = useState(profile?.base_url ?? "");
  const [key, setKey] = useState("");
  const [status, setStatus] = useState<{ text: string; kind: "" | "ok" | "error" }>({ text: "", kind: "" });
  const [busy, setBusy] = useState(false);
  const payload = () => ({ provider, model: model.trim(), base_url: baseUrl.trim() || null, api_key: key.trim() || null });

  const test = async () => {
    if (!baseUrl.trim()) return setStatus({ text: t("연결을 테스트하려면 Base URL을 입력하세요"), kind: "error" });
    setBusy(true); setStatus({ text: t("연결 확인 중…"), kind: "" });
    try { await api.testLlmProvider({ ...payload(), model: model.trim() || "-" }); setStatus({ text: t("연결되었습니다"), kind: "ok" }); }
    catch (failure) { setStatus({ text: failure instanceof Error ? failure.message : t("연결하지 못했습니다"), kind: "error" }); }
    finally { setBusy(false); }
  };
  const save = async () => {
    if (!model.trim()) return setStatus({ text: t("모델 이름을 입력하세요"), kind: "error" });
    // A local Ollama server takes no credential; every other provider does.
    if (!profile?.has_key && !key.trim() && provider !== "ollama") return setStatus({ text: t("API 키를 입력하세요"), kind: "error" });
    setBusy(true); setStatus({ text: t("저장 중…"), kind: "" });
    try {
      await api.saveLlmProvider(profile?.id ?? null, payload());
      // Renaming the active model must keep it active, or Runs would silently fall back.
      if (profile && isActive) await api.activateLlmProvider(profile.id);
      await onSaved(!profile);
    } catch (failure) { setStatus({ text: failure instanceof Error ? failure.message : t("저장하지 못했습니다"), kind: "error" }); setBusy(false); }
  };

  return (
    <Sheet open onClose={onClose} title={profile ? t("모델 편집") : t("모델 추가")} description={profile ? t("저장하면 사용 중인 모델도 바로 반영됩니다") : t("추가한 모델은 이후 모든 Run에서 쓸 수 있습니다")} className="max-w-md" bodyClassName="flex flex-col gap-4 p-5">
      <Field label="Provider"><Select aria-label="Provider" value={provider} onChange={(event) => setProvider(event.target.value)}>{PROVIDERS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</Select></Field>
      <Field label={t("모델")} required><Input aria-label={t("모델")} value={model} onChange={(event) => setModel(event.target.value)} placeholder="deepseek-chat" autoComplete="off" /></Field>
      <Field label="Base URL"><Input aria-label="Base URL" value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} placeholder={BASE_HINTS[provider] ?? "https://"} autoComplete="off" /></Field>
      {provider === "ollama" && <div className="flex flex-wrap gap-2">
        {OLLAMA_PRESETS.map(([label, url]) => <Button key={url} appearance="subtle" label={label} onClick={() => setBaseUrl(url)} />)}
      </div>}
      <Field label={t("API 키")} required={provider !== "ollama" && !profile?.has_key} hint={provider === "ollama" ? t("로컬 Ollama는 키가 필요 없습니다. Ollama Cloud는 API 키가 필요합니다.") : t("키는 서버에 암호화되어 저장되고 화면에는 다시 표시되지 않습니다")}><Input aria-label={t("API 키")} type="password" value={key} onChange={(event) => setKey(event.target.value)} placeholder={profile?.has_key ? t("저장된 키 유지 (바꿀 때만 입력)") : t("API 키")} autoComplete="off" /></Field>
      <p role="status" className={`m-0 min-h-5 text-sm ${status.kind === "error" ? "text-destructive" : "text-muted-foreground"}`}>{status.text}</p>
      <div className="mt-auto flex justify-end gap-2">
        <Button appearance="secondary" label={t("연결 테스트")} disabled={busy} onClick={() => void test()} />
        <Button appearance="primary" label={t("저장")} disabled={busy} onClick={() => void save()} />
      </div>
    </Sheet>
  );
}
