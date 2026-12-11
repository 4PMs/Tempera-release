import { api } from "@/api/client";

import { draftRequest, quickContext, type Target } from "./quickRunModel";
import { containerIdList, loadSettings } from "./runSettings";

const RUN_TARGET_KEY = "tempera-target-environment";
const stored = () => { try { return localStorage.getItem(RUN_TARGET_KEY) || ""; } catch { return ""; } };

export class QuickRunError extends Error {}

let pendingDraft: Promise<string> | null = null;

/**
 * Reserves a draft Run and opens it immediately; model and target can be set after.
 *
 * Two quick presses must not reserve two Runs: while a request is in flight the same promise is returned, so the second press
 * lands on the Run the first one created instead of leaving an orphan draft behind.
 */
export function createQuickDraft(): Promise<string> {
  pendingDraft ??= reserveDraft().finally(() => { pendingDraft = null; });
  return pendingDraft;
}

async function reserveDraft(): Promise<string> {
  let context: ReturnType<typeof quickContext>;
  try {
    // Only name/base_url are used here, so the per-target connectivity probe (seconds per environment) is skipped —
    // it would otherwise make every quick-start click wait on a live reachability check nobody asked for.
    const [providers, active, environments] = await Promise.all([api.llmProviders(), api.activeProvider(), api.getEnvironments({ probe: false })]);
    context = quickContext(providers, active as { model?: string; has_key?: boolean }, environments, stored());
  } catch (error) {
    throw new QuickRunError(`환경/모델 정보를 불러오지 못했습니다 · ${error instanceof Error ? error.message : ""}`);
  }
  // A draft with no model can never start (the server refuses the first instruction), so it is refused here, where the
  // operator can still fix it, instead of after they have typed a goal. A missing target is fine: the first message may name it.
  if (!context.model) throw new QuickRunError("모델이 설정되지 않았습니다 · LLM 페이지에서 먼저 등록하세요");
  const settings = loadSettings();
  const request = draftRequest(context.model, context.environment, { httpTestMode: settings.httpTestMode, containerIds: containerIdList(settings.attackerContainers) });
  try {
    const created = await api.createDraftRun(request) as { run_id: string };
    return created.run_id;
  } catch (error) {
    throw new QuickRunError(`시작하지 못했습니다 · ${error instanceof Error ? error.message : ""}`);
  }
}

/**
 * A draft's model is fixed when it is reserved: switching reserves a new draft in the same environment and removes the old one.
 * When the draft had no environment, the new draft keeps having none, so the first message still decides the target; it is
 * never pointed at some other environment just to have one.
 */
export async function switchDraftModel(run: { run_id: string; environment?: string | null }, picked: { model: string; provider: string }): Promise<string> {
  let target: Target | null = null;
  if (run.environment) {
    const environments = await api.getEnvironments({ probe: false }) as Target[];
    target = environments.find((item) => item.name === run.environment) ?? null;
    if (!target) throw new QuickRunError("이 Run의 환경을 찾지 못했습니다 · 환경 목록에서 다시 선택하세요");
  }
  const settings = loadSettings();
  const created = await api.createDraftRun(draftRequest(picked, target, { httpTestMode: settings.httpTestMode, containerIds: containerIdList(settings.attackerContainers) })) as { run_id: string };
  await api.deleteRun(run.run_id).catch(() => undefined);
  return created.run_id;
}
