import { useState } from "react";
import { api } from "@/api/client";
import { t } from "@/i18n";
import { createQuickDraft } from "./quickRun";
import { loadSettings, saveSettings } from "./runSettings";

export function QuickRunPage({ onStarted }: { onStarted: (runId: string) => void }) {
  const [input, setInput] = useState("");
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState("");
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [settings, setSettings] = useState(loadSettings);

  const handleSubmit = async () => {
    const content = input.trim();
    if (!content || starting) return;
    setStarting(true);
    setError("");
    try {
      const runId = await createQuickDraft();
      await (api.addRunPrompt as (id: string, content: string) => Promise<unknown>)(runId, content);
      onStarted(runId);
    } catch (err) {
      setError(err instanceof Error ? err.message : t("시작하지 못했습니다"));
      setStarting(false);
    }
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col items-center justify-center gap-6 p-8">
      <div className="w-full max-w-xl">
        <h2 className="mb-1 text-sm font-semibold text-foreground">{t("빠른 Run")}</h2>
        <p className="mb-4 text-xs text-muted-foreground">{t("점검 목표를 입력하면 바로 에이전트가 시작됩니다")}</p>
        <div className="rounded-lg border border-input bg-background focus-within:border-ring">
          <textarea
            autoFocus
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                void handleSubmit();
              }
            }}
            rows={4}
            maxLength={4000}
            disabled={starting}
            placeholder={t("목표를 입력하세요 (Shift+Enter로 줄바꿈)")}
            className="w-full resize-none rounded-t-lg bg-transparent px-4 pt-4 text-sm outline-none placeholder:text-muted-foreground disabled:opacity-60"
          />
          <div className="flex items-center justify-between px-3 pb-3 pt-1">
            <span className="text-xs text-muted-foreground">
              {input.length > 3600 && <span className={input.length >= 4000 ? "font-medium text-destructive" : undefined}>{input.length}/4000</span>}
            </span>
            <button
              type="button"
              onClick={() => void handleSubmit()}
              disabled={!input.trim() || starting}
              className="rounded-md bg-primary px-4 py-1.5 text-xs font-medium text-primary-foreground disabled:cursor-not-allowed disabled:opacity-40"
            >
              {starting ? t("시작하는 중…") : t("시작")}
            </button>
          </div>
        </div>
        {error && (
          <p role="alert" className="mt-3 rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive">
            {error}
          </p>
        )}
        <div className="mt-3">
          <button type="button" onClick={() => setAdvancedOpen((open) => !open)} className="border-0 bg-transparent p-0 text-xs text-muted-foreground shadow-none underline-offset-2 hover:text-foreground hover:underline">
            {advancedOpen ? t("고급 설정 닫기") : t("고급 설정")}
          </button>
          {advancedOpen && (
            <div className="mt-2 flex flex-col gap-2 rounded-lg border border-border p-3">
              <div className="flex items-center justify-between gap-3">
                <span className="text-xs font-medium">{t("HTTP 테스트 모드")}</span>
                <div role="radiogroup" aria-label={t("HTTP 테스트 모드")} className="inline-flex shrink-0 rounded-lg border border-border p-0.5">
                  {[{ value: "read_only" as const, label: t("읽기 전용") }, { value: "active_test" as const, label: t("활성 테스트") }].map((option) => {
                    const on = settings.httpTestMode === option.value;
                    return (
                      <button key={option.value} type="button" role="radio" aria-checked={on}
                        onClick={() => setSettings((prev) => { const next = { ...prev, httpTestMode: option.value }; saveSettings(next); return next; })}
                        className={`rounded-md px-2.5 py-1 text-xs font-medium ${on ? "bg-foreground text-background" : "text-muted-foreground hover:text-foreground"}`}>
                        {option.label}
                      </button>
                    );
                  })}
                </div>
              </div>
              <label className="flex flex-col gap-1">
                <span className="text-xs font-medium">{t("공격 컨테이너")} <span className="font-normal text-muted-foreground">{t("쉼표로 구분")}</span></span>
                <input
                  value={settings.attackerContainers}
                  onChange={(e) => setSettings((prev) => { const next = { ...prev, attackerContainers: e.target.value }; saveSettings(next); return next; })}
                  placeholder={t("예: tempera-attacker")}
                  className="rounded-md border border-input bg-background px-2.5 py-1.5 text-xs outline-none focus:border-ring"
                />
              </label>
              <p className="m-0 text-xs text-muted-foreground">{t("nmap·sqlmap 등을 실행할, 이미 떠 있는 컨테이너의 이름/ID입니다. Console이 직접 만들지 않습니다.")}</p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
