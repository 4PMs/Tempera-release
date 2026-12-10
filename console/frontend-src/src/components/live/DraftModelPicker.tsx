import { useEffect, useState, type ReactNode } from "react";
import { toast } from "sonner";
import { api, type LlmProfile } from "@/api/client";
import { t } from "@/i18n";
import { Check, ChevronDown, Sparkles } from "@/components/ui/icons";
import { Popover } from "@/components/ui/popover";
import { ModelLogo, logoFor } from "../run-start/ModelLogo";
import { switchDraftModel } from "../run-start/quickRun";

type Draft = { run_id: string; status?: string; model?: string; environment?: string | null };

/**
 * A draft Run's model, chosen above its first instruction. The server fixes a Run's model when the draft is reserved, so picking another
 * reserves a new draft in the same environment and opens it. Once the first instruction starts the agent the model is fixed and the picker is gone;
 * a Run that is not a draft, or when no model has a key, never shows it.
 */
export function DraftModelPicker({ runId, onOpenRun, fallback = null }: { runId: string; onOpenRun?: (runId: string) => void; /** Shown in the picker's place once the model is fixed. */ fallback?: ReactNode }) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const [models, setModels] = useState<LlmProfile[]>([]);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let current = true;
    let timer: number | undefined;
    // A switch opens another draft (same component, new runId): the previous draft's busy state does not belong to it.
    setBusy(false);
    setDraft(null);
    const read = () => api.getRunSummary(runId).then((run: Draft) => {
      if (!current) return;
      if (run.status === "draft") { setDraft(run); timer = window.setTimeout(read, 1500); } else setDraft(null);
    }).catch(() => { if (current) timer = window.setTimeout(read, 1500); });
    void read();
    api.llmProviders().then((list) => { if (current) setModels(list.filter((item) => item.has_key)); }).catch(() => undefined);
    return () => { current = false; window.clearTimeout(timer); };
  }, [runId]);

  if (!draft || models.length === 0 || !onOpenRun) return <>{fallback}</>;
  const chosen = models.find((item) => item.model === draft.model);
  const change = async (id: string) => {
    const picked = models.find((item) => String(item.id) === id);
    if (!picked || picked.model === draft.model) return;
    setBusy(true);
    try { onOpenRun?.(await switchDraftModel({ run_id: runId, environment: draft.environment }, picked)); }
    catch (error) { toast.error(`${t("모델을 바꾸지 못했습니다")} · ${error instanceof Error ? error.message : ""}`); setBusy(false); }
  };
  const name = chosen?.model ?? draft.model ?? "";
  return (
    <Popover align="start" side="bottom" className="w-64" trigger={({ open, toggle }) => (
      <button type="button" aria-haspopup="listbox" aria-expanded={open} aria-label={`${t("모델 선택")}: ${name}`} disabled={busy} onClick={toggle}
        className="inline-flex h-8 min-w-0 items-center gap-1.5 rounded-lg border-0 bg-transparent px-2 text-xs font-medium text-muted-foreground shadow-none transition-colors hover:bg-accent hover:text-foreground disabled:opacity-55">
        {logoFor(name) ? <ModelLogo model={name} className="size-3.5" /> : <Sparkles className="size-3.5 shrink-0" aria-hidden />}
        <span className="truncate">{name}</span><ChevronDown className="size-3.5 shrink-0" aria-hidden />
      </button>
    )}>
      {(close) => (
        <div role="listbox" aria-label={t("모델 선택")}>
          {models.map((item) => {
            const on = item.model === draft.model;
            return (
              <button key={item.id} type="button" role="option" aria-selected={on} onClick={() => { close(); void change(String(item.id)); }}
                className="flex w-full items-center gap-2 rounded-md border-0 bg-transparent px-2.5 py-2 text-left text-sm shadow-none transition-colors hover:bg-accent">
                {logoFor(item.model) ? <ModelLogo model={item.model} className="size-4" /> : <Sparkles className="size-4 shrink-0 text-muted-foreground" aria-hidden />}
                <span className="min-w-0 flex-1 truncate">{item.model}</span>
                {on && <Check className="size-4 shrink-0" aria-hidden />}
              </button>
            );
          })}
        </div>
      )}
    </Popover>
  );
}
