import { api } from "@/api/client";

import { reviewBeforeStart } from "./contractReview";
import { draftRequest, quickContext, type Target } from "./quickRunModel";

const RUN_TARGET_KEY = "tempera-target-environment";
const stored = () => { try { return localStorage.getItem(RUN_TARGET_KEY) || ""; } catch { return ""; } };

export class QuickRunError extends Error {}

/** Reserves a draft Run with the default model and environment; returns its id. A failure says what is missing. */
export async function createQuickDraft(): Promise<string> {
  let context: ReturnType<typeof quickContext>;
  try {
    const [providers, active, environments] = await Promise.all([api.llmProviders(), api.activeProvider(), api.getEnvironments()]);
    context = quickContext(providers, active as { model?: string; has_key?: boolean }, environments, stored());
  } catch (error) {
    throw new QuickRunError(`환경/모델 정보를 불러오지 못했습니다 · ${error instanceof Error ? error.message : ""}`);
  }
  if (!context.model) throw new QuickRunError("모델이 설정되지 않았습니다 · LLM 페이지에서 먼저 등록하세요");
  if (!context.environment) throw new QuickRunError("등록된 환경이 없습니다 · 환경을 먼저 추가하세요");
  const request = draftRequest(context.model, context.environment);
  const refused = await reviewBeforeStart(request, 1, true);
  if (refused) throw new QuickRunError(refused);
  try {
    const created = await api.createDraftRun(request) as { run_id: string };
    return created.run_id;
  } catch (error) {
    throw new QuickRunError(`시작하지 못했습니다 · ${error instanceof Error ? error.message : ""}`);
  }
}

/** A draft's model is fixed when it is reserved: switching reserves a new draft in the same environment and removes the old one. */
export async function switchDraftModel(run: { run_id: string; environment?: string | null }, picked: { model: string; provider: string }): Promise<string> {
  const environments = await api.getEnvironments() as Target[];
  const environment = environments.find((item) => item.name === run.environment) ?? environments[0];
  if (!environment) throw new QuickRunError("등록된 환경이 없습니다");
  const created = await api.createDraftRun(draftRequest(picked, environment)) as { run_id: string };
  await api.deleteRun(run.run_id).catch(() => undefined);
  return created.run_id;
}
