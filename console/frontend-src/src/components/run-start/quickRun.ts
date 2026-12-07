import { api } from "@/api/client";
import { toast } from "@/components/ui/sonner";
import { t } from "@/i18n";

import { DEFAULT_ASSET_TYPE } from "../environments/envModel";
import { suggestName } from "../environments/registerModel";
import { CANCELLED, reviewBeforeStart } from "./contractReview";
import { askTarget } from "./quickTarget";
import { draftRequest, quickContext, type Target } from "./quickRunModel";

const RUN_TARGET_KEY = "tempera-target-environment";
const stored = () => { try { return localStorage.getItem(RUN_TARGET_KEY) || ""; } catch { return ""; } };

export class QuickRunError extends Error {}

/**
 * Registers the environment for an address typed in place of a registered one, and starts the automatic recon with the active LLM.
 * Recon is only a head start: where the server cannot run it, the environment is registered without it. A name that is taken
 * already belongs to this address's earlier registration, so it is reused.
 */
async function registerTarget(address: string): Promise<Target> {
  const name = suggestName(address);
  if (!name) throw new QuickRunError("주소 형식이 올바르지 않습니다.");
  const base_url = address.includes("://") ? address : `http://${address}`;
  const body = { name, base_url, asset_type: DEFAULT_ASSET_TYPE, stage: "lab" };
  try {
    let created: Target & { recon_job?: { id: string } };
    try {
      created = await api.registerEnvironment({ ...body, auto_recon: true }) as typeof created;
    } catch (error) {
      if (!(error instanceof Error && error.message.toLowerCase().includes("recon"))) throw error;
      created = await api.registerEnvironment(body) as typeof created;
    }
    if (created.recon_job?.id) toast.info(t("자동 recon을 시작했습니다."));
    return { name: created.name ?? name, base_url: created.base_url ?? base_url };
  } catch (error) {
    const message = error instanceof Error ? error.message : "";
    if (message.includes("already exists")) {
      const known = (await api.getEnvironments() as Target[]).find((item) => item.name === name);
      if (known) return known;
    }
    throw new QuickRunError(`환경을 등록하지 못했습니다 · ${message}`);
  }
}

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
  let environment = context.environment;
  if (!environment) {
    const address = await askTarget();
    if (!address) throw new QuickRunError(CANCELLED);
    environment = await registerTarget(address);
  }
  const request = draftRequest(context.model, environment);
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
