import { useEffect, useState } from "react";
import { toast } from "sonner";
import { api, type LlmProfile } from "@/api/client";
import { t } from "@/i18n";
import { switchDraftModel } from "../run-start/quickRun";

type Draft = { run_id: string; status?: string; model?: string; environment?: string | null };

/**
 * A draft Run's model, chosen above its first instruction. The server fixes a Run's model when the draft is reserved, so picking another
 * reserves a new draft in the same environment and opens it. Once the first instruction starts the agent the model is fixed and the picker is gone;
 * a Run that is not a draft, or when no model has a key, never shows it.
 */
export function DraftModelPicker({ runId, onOpenRun }: { runId: string; onOpenRun: (runId: string) => void }) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const [models, setModels] = useState<LlmProfile[]>([]);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let current = true;
    let timer: number | undefined;
    const read = () => api.getRunSummary(runId).then((run: Draft) => {
      if (!current) return;
      if (run.status === "draft") { setDraft(run); timer = window.setTimeout(read, 1500); } else setDraft(null);
    }).catch(() => { if (current) timer = window.setTimeout(read, 1500); });
    void read();
    api.llmProviders().then((list) => { if (current) setModels(list.filter((item) => item.has_key)); }).catch(() => undefined);
    return () => { current = false; window.clearTimeout(timer); };
  }, [runId]);

  if (!draft || models.length === 0) return null;
  const chosen = models.find((item) => item.model === draft.model);
  const change = async (id: string) => {
    const picked = models.find((item) => String(item.id) === id);
    if (!picked || picked.model === draft.model) return;
    setBusy(true);
    try { onOpenRun(await switchDraftModel({ run_id: runId, environment: draft.environment }, picked)); }
    catch (error) { toast.error(`${t("모델을 바꾸지 못했습니다")} · ${error instanceof Error ? error.message : ""}`); setBusy(false); }
  };
  return (
    <div className="flex items-center gap-2 px-4 pb-2 text-xs text-muted-foreground">
      <label htmlFor="draft-model">{t("모델")}</label>
      <select id="draft-model" value={chosen ? String(chosen.id) : ""} disabled={busy} onChange={(event) => void change(event.target.value)} aria-label={t("모델 선택")} className="h-7 rounded-md border border-input bg-background px-2 text-xs text-foreground disabled:opacity-50">
        {!chosen && <option value="" disabled>{draft.model ?? ""}</option>}
        {models.map((item) => <option key={item.id} value={String(item.id)}>{item.model}</option>)}
      </select>
    </div>
  );
}
