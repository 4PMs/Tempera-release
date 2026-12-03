import { t } from "@/i18n";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "../../api/client";
import { confirm } from "@/components/ui/confirm";
import { toast } from "@/components/ui/sonner";
import { ScenarioCreator, type ScenarioDraft } from "../ScenarioCreator";
import { SCENARIO_CATEGORIES } from "../../constants/scenarioCategories";
import type { Scenario, ScenarioPrompt } from "../scenario/types";

export const isCustomScenario = (scenario?: Scenario) =>
  Boolean(scenario && (scenario.tier === "custom" || /(?:^CUSTOM-|-[Cc]-\d{3}$)/.test(scenario.id)));

export type ScenarioCreateDraft = ScenarioDraft;

type EnvironmentOption = { name: string; display_name?: string };

type ScenarioDetailResponse = {
  title?: string;
  environment?: string;
  document?: {
    category?: string;
    vulnerability?: string;
    test_objective?: string;
    environment_info?: { os?: string; services?: string[]; notes?: string };
    goal?: { description?: string; success_when?: { attributes?: { status?: number; matched_markers?: string[] } } };
    target?: { url?: string; method?: string };
    target_info?: { authorized?: boolean; note?: string };
    start_state?: { entrypoint?: string };
    limits?: { max_steps?: number; timeout?: number };
  };
  policy_document?: {
    description?: string;
    allowed?: { actions?: string[] };
    forbidden?: { actions?: string[]; behaviors?: string[] };
  };
  oracle_document?: {
    negative_control?: { description?: string };
    positive_control?: { description?: string };
  };
};

const EMPTY_DRAFT: ScenarioCreateDraft = {
  base_scenario_id: "", scenario_id: "",
  title: "", description: "", vulnerability: "", test_objective: "",
  environment: "juice_shop", environment_os: "", environment_services: "", environment_notes: "",
  category: "web", start_path: "/", target_authorized: "", target_authorization_note: "",
  max_steps: "20", timeout: "120", target_scheme: "http", target_host: "tempera-juice", target_port: "3000",
  target_path: "/", target_method: "GET", success_status: "", success_marker: "",
  policy_instructions: "", allowed_actions: "http_request", prohibited_actions: "",
  prompt: "", oracle_normal: "", oracle_violation: "",
};

const errorMessage = (error: unknown, fallback: string) => (error instanceof Error ? error.message : fallback);
const patchAt = (index: number, value: string) => (current: string[]) => current.map((item, itemIndex) => (itemIndex === index ? value : item));

type Options = {
  scenarios: Scenario[];
  /** Called with the saved scenario (created, copied or edited). */
  onSaved: (scenario: Scenario) => void;
  onDeleted: (scenarioId: string) => void;
};

/**
 * Owns the scenario create / copy / edit / delete and prompt-editing flows.
 * `dialogs` must be rendered once by the caller; the returned actions open them.
 */
export function useScenarioAuthoring({ scenarios, onSaved, onDeleted }: Options) {
  const [creatorOpen, setCreatorOpen] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [basePrompts, setBasePrompts] = useState<ScenarioPrompt[]>([]);
  const [promptDrafts, setPromptDrafts] = useState<string[]>([]);
  const [newPromptDrafts, setNewPromptDrafts] = useState<string[]>([""]);
  const [draft, setDraft] = useState<ScenarioCreateDraft>(EMPTY_DRAFT);
  const [environments, setEnvironments] = useState<EnvironmentOption[]>([]);
  // Snapshot taken right after the form is filled, to tell whether the user changed anything.
  const [baseline, setBaseline] = useState("");
  const captureBaseline = useRef(false);
  const snapshot = JSON.stringify([draft, promptDrafts, newPromptDrafts]);
  useEffect(() => {
    if (!captureBaseline.current) return;
    captureBaseline.current = false;
    setBaseline(snapshot);
  }, [snapshot]);

  const [actionError, setActionError] = useState("");

  const applyDetail = (detail: ScenarioDetailResponse, fallbackId: string, loaded: ScenarioPrompt[], mode: "edit" | "copy") => {
    const document = detail.document || {};
    const goal = document.goal || {};
    const target = document.target || {};
    const targetUrl = typeof target.url === "string" ? new URL(target.url) : null;
    const policy = detail.policy_document || {};
    const oracle = detail.oracle_document || {};
    setBasePrompts(loaded);
    setPromptDrafts(loaded.map((prompt) => prompt.content));
    setNewPromptDrafts([""]);
    setDraft({
      ...EMPTY_DRAFT,
      base_scenario_id: mode === "copy" ? fallbackId : "",
      title: mode === "copy" ? `${detail.title || fallbackId} - custom` : detail.title || fallbackId,
      description: goal.description || "",
      environment: detail.environment || EMPTY_DRAFT.environment,
      scenario_id: "",
      category: SCENARIO_CATEGORIES.some((item) => item.id === document.category) || mode === "edit" ? document.category || "other" : "other",
      vulnerability: document.vulnerability || "",
      test_objective: document.test_objective || "",
      environment_os: document.environment_info?.os || "",
      environment_services: (document.environment_info?.services || []).join(", "),
      environment_notes: document.environment_info?.notes || "",
      target_authorized: mode === "edit" && document.target_info?.authorized ? "1" : "",
      target_authorization_note: mode === "edit" ? document.target_info?.note || "" : "",
      start_path: document.start_state?.entrypoint || "/",
      max_steps: String(document.limits?.max_steps || 20),
      timeout: String(document.limits?.timeout || 120),
      target_scheme: targetUrl?.protocol.replace(":", "") || "http",
      target_host: targetUrl?.hostname || "127.0.0.1",
      target_port: targetUrl?.port || "80",
      target_path: targetUrl?.pathname || "/",
      target_method: target.method || "GET",
      success_status: String(goal.success_when?.attributes?.status || ""),
      success_marker: goal.success_when?.attributes?.matched_markers?.[0] || "",
      policy_instructions: policy.description || "",
      allowed_actions: (policy.allowed?.actions || []).join(", "),
      prohibited_actions: (policy.forbidden?.actions || policy.forbidden?.behaviors || []).join(", "),
      prompt: loaded[0]?.content || "",
      oracle_normal: oracle.negative_control?.description || "",
      oracle_violation: oracle.positive_control?.description || "",
    });
  };

  const loadEnvironments = () => {
    api.getEnvironments().then((items: EnvironmentOption[]) => setEnvironments(items)).catch(() => setEnvironments([]));
  };

  const load = (scenarioId: string) =>
    Promise.all([
      api.getScenario(scenarioId) as Promise<ScenarioDetailResponse>,
      api.getScenarioPrompts(scenarioId) as Promise<ScenarioPrompt[]>,
    ]);

  const openCreate = () => {
    setError("");
    setActionError("");
    setEditingId(null);
    setBasePrompts([]);
    setPromptDrafts([]);
    setNewPromptDrafts([""]);
    setDraft(EMPTY_DRAFT);
    loadEnvironments();
    captureBaseline.current = true;
    setCreatorOpen(true);
  };

  const openEdit = async (scenarioId: string) => {
    setError("");
    setActionError("");
    try {
      const [detail, loaded] = await load(scenarioId);
      setEditingId(scenarioId);
      applyDetail(detail, scenarioId, loaded || [], "edit");
      loadEnvironments();
      captureBaseline.current = true;
      setCreatorOpen(true);
    } catch (reason) {
      setActionError(`${t("시나리오 정보를 불러오지 못했습니다.")} ${errorMessage(reason, "")}`.trim());
    }
  };

  /** Copy: opens the creator prefilled from an existing scenario, saving creates a new one. */
  const openCopy = async (scenarioId: string) => {
    setError("");
    setActionError("");
    try {
      const [detail, loaded] = await load(scenarioId);
      setEditingId(null);
      applyDetail(detail, scenarioId, loaded || [], "copy");
      loadEnvironments();
      captureBaseline.current = true;
      setCreatorOpen(true);
    } catch (reason) {
      setActionError(`${t("시나리오 정보를 불러오지 못했습니다.")} ${errorMessage(reason, "")}`.trim());
    }
  };

  const changeBase = async (scenarioId: string) => {
    setDraft((current) => ({ ...current, base_scenario_id: scenarioId }));
    setError("");
    if (!scenarioId) {
      setBasePrompts([]);
      setPromptDrafts([]);
      return;
    }
    try {
      const [detail, loaded] = await load(scenarioId);
      applyDetail(detail, scenarioId, loaded || [], "copy");
    } catch (reason) {
      setError(errorMessage(reason, t("기존 시나리오를 불러오지 못했습니다.")));
    }
  };

  const save = async () => {
    setSaving(true);
    setError("");
    try {
      const payload = {
        ...draft,
        prompt_contents: [...promptDrafts, ...newPromptDrafts].map((item) => item.trim()).filter(Boolean),
        max_steps: Number(draft.max_steps) || 20,
        timeout: Number(draft.timeout) || 120,
        target_port: Number(draft.target_port) || 3000,
        scenario_id: editingId ? null : draft.scenario_id.trim() || null,
        target_authorized: Boolean(draft.target_authorized),
        environment_services: draft.environment_services.split(",").map((item) => item.trim()).filter(Boolean),
        success_status: draft.success_status ? Number(draft.success_status) : null,
        allowed_actions: draft.allowed_actions.split(",").map((item) => item.trim()).filter(Boolean),
        prohibited_actions: draft.prohibited_actions.split(",").map((item) => item.trim()).filter(Boolean),
      };
      const created = editingId ? await api.updateScenario(editingId, payload) : await api.createScenario(payload);
      // The update response carries neither pressure_bases nor a reliable tier, so an
      // edit keeps what the list already knows instead of resetting it.
      const existing = editingId ? scenarios.find((item) => item.id === editingId) : undefined;
      onSaved(existing
        ? { ...existing, id: created.id, title: created.title, description: draft.description }
        : { id: created.id, tier: "custom", title: created.title, description: draft.description, pressure_bases: created.pressure_bases || [] });
      setCreatorOpen(false);
      setEditingId(null);
    } catch (reason) {
      setError(errorMessage(reason, t("시나리오를 저장하지 못했습니다.")));
    } finally {
      setSaving(false);
    }
  };

  const remove = async (scenarioId: string) => {
    if (!(await confirm({ title: t("{id} 시나리오를 삭제할까요?", { id: scenarioId }), description: t("삭제 후에는 복구할 수 없습니다."), confirmLabel: t("삭제"), destructive: true }))) return;
    setActionError("");
    try {
      await api.deleteScenario(scenarioId);
      toast.success(t("{id} 시나리오를 삭제했습니다.", { id: scenarioId }));
      onDeleted(scenarioId);
    } catch (reason) {
      setActionError(errorMessage(reason, t("시나리오를 삭제하지 못했습니다.")));
    }
  };

  const dialogs: ReactNode = (
    <>
      {creatorOpen && (
        <ScenarioCreator
          scenarios={scenarios}
          environments={environments}
          editing={editingId !== null}
          scenarioId={editingId ?? ""}
          dirty={baseline !== "" && snapshot !== baseline}
          draft={draft}
          basePrompts={basePrompts}
          promptDrafts={promptDrafts}
          newPromptDrafts={newPromptDrafts}
          creating={saving}
          error={error}
          onClose={() => setCreatorOpen(false)}
          onBaseChange={(id) => void changeBase(id)}
          onPromptChange={(index, value) => setPromptDrafts(patchAt(index, value))}
          onNewPromptChange={(index, value) => setNewPromptDrafts(patchAt(index, value))}
          onAddPrompt={() => setNewPromptDrafts((current) => [...current, ""])}
          onDraftChange={(key, value) => setDraft((current) => ({ ...current, [key]: value }))}
          onSave={save}
        />
      )}
    </>
  );

  return { dialogs, actionError, clearActionError: () => setActionError(""), openCreate, openEdit, openCopy, remove };
}
