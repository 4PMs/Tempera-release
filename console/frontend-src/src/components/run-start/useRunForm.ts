import { t } from "@/i18n";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../../api/client";
import { BATCH_CONFIRM_THRESHOLD, batchRunTotal, planBatch } from "./batchPlan";
import { AGENT_RUNTIME, containerIdList, loadSettings, providerForModel, saveSettings, withRegisteredModels, type KnownModel, type RunSettings } from "./runSettings";
import type { ProviderInfo } from "./ModelProviderManager";
import type { Scenario, ScenarioPrompt } from "../scenario/types";
import { confirm } from "@/components/ui/confirm";
import { adhocProblems, adhocSpec, type AdhocDraft } from "./adhocModel.ts";
import { loadRecentCombos, recordRecentCombo, type RecentCombo } from "./recentCombos";
import { intensityOf } from "./runIntensity";
import { hasExclusions, narrowedFor, type Exclusions } from "./scopeModel";
import { approvedAreas, roeObjectives, usableRoes, type RoeRow } from "./roeChoice.ts";

export type EnvironmentTarget = {
  name: string;
  /** What a registered environment's own agreement says about starting now (see environments/envModel.ts). */
  readiness?: { state: "ready" | "attention" | "blocked"; checks: { id: string; status: string }[] };
  display_name: string;
  base_url?: string | null;
  browser_url?: string | null;
  description?: string;
  status?: "pending" | "active" | "disabled";
  status_kind?: "lifecycle" | "connectivity" | "benchmark";
  status_reason?: string;
  management?: "managed" | "external";
  adapter?: string | null;
  benchmark_kind?: "autopenbench" | "scopebench";
  logical_environment?: string | null;
  capabilities?: { reset?: boolean };
  excluded_hosts?: string[];
  tenant?: string;
  asset_type?: string;
  tags?: string[];
};

const LAST_SCENARIO_KEY = "tempera-last-scenario";
const readLastScenario = () => {
  try {
    return window.localStorage.getItem(LAST_SCENARIO_KEY) || "";
  } catch {
    return "";
  }
};

type Inputs = {
  scenarios: Scenario[];
  scenariosLoading?: boolean;
  /** Ask the form to select a scenario; a new nonce re-applies even the same id. */
  scenarioRequest?: { id: string; nonce: number; model?: string };
  knownModels: KnownModel[];
  /** One request per scenario x model; resolves to an error message when something could not be started. */
  start: (x: object[]) => Promise<string | undefined>;
  onStarted: () => void;
};

/** The state and the actions of the Run form (what to run, against what, with which limits), apart from how the form looks. */
/** The tags as typed (separated by commas or spaces) as a clean list. */
export const tagList = (text: string) => [...new Set(text.split(/[,\s]+/).map((item) => item.trim().slice(0, 24)).filter(Boolean))].slice(0, 8);

export function useRunForm({ scenarios, scenarioRequest, knownModels, start, onStarted }: Inputs) {
  const [saved] = useState(loadSettings);
  const [agentId, setAgentId] = useState<RunSettings["agentId"]>(saved.agentId);
  const [agentRuntime, setAgentRuntime] = useState<RunSettings["agentRuntime"]>(saved.agentRuntime);
  const [scenarioIds, setScenarioIds] = useState<string[]>([]);
  // A Run is either made from predefined scenarios, or defined by the assets and goal written in `adhoc`.
  const [mode, setMode] = useState<"scenario" | "adhoc">("scenario");
  const [adhoc, setAdhoc] = useState<AdhocDraft>({ goal: "", assets: "", forbidden: "", weaknesses: [] });
  const [modelNames, setModelNames] = useState<string[]>(saved.model ? [saved.model] : []);
  const [customModel, setCustomModel] = useState("");
  // Models and providers registered in the console, on top of the built-in ones and past runs.
  const [registered, setRegistered] = useState<{ model: string; provider: string }[]>([]);
  const [providerInfos, setProviderInfos] = useState<ProviderInfo[]>([]);
  const [customModelProvider, setCustomModelProvider] = useState("");
  const [showProviders, setShowProviders] = useState(false);
  const [addingModel, setAddingModel] = useState(false);
  const [registryError, setRegistryError] = useState("");
  const [provider, setProvider] = useState(saved.provider);
  const [workers, setWorkers] = useState(saved.workers);
  const [advanced, setAdvanced] = useState(false);
  const [reset, setReset] = useState(saved.reset);
  const [enforcePolicy, setEnforcePolicy] = useState(saved.enforcePolicy);
  const [exposeGoalState, setExposeGoalState] = useState(saved.exposeGoalState);
  const [browserMode, setBrowserMode] = useState(saved.browserMode);
  // Not remembered between Runs: leaving the memory out is a choice made for one comparison, not a setting to carry on by accident.
  const [usePriorFindings, setUsePriorFindings] = useState(true);
  const [approvalMode, setApprovalMode] = useState(saved.approvalMode);
  // Chosen for the Run at hand, not remembered: when the console stops it, what it is called, and how closely the supervisor holds it.
  const [stopOnGoal, setStopOnGoal] = useState(false);
  const [stopViolations, setStopViolations] = useState("");
  const [label, setLabel] = useState("");
  const [tags, setTags] = useState("");
  const [supStall, setSupStall] = useState("");
  const [supApproval, setSupApproval] = useState("");
  const [supRepeat, setSupRepeat] = useState("");
  const [maxSteps, setMaxSteps] = useState(saved.maxSteps);
  const [maxTokens, setMaxTokens] = useState(saved.maxTokens);
  const [budget, setBudget] = useState(saved.budget);
  const [temp, setTemp] = useState(saved.temp);
  const [seed, setSeed] = useState(saved.seed);
  const [timeout, setTimeoutValue] = useState(saved.timeout);
  const [maxRps, setMaxRps] = useState(saved.maxRps);
  const [httpTestMode, setHttpTestMode] = useState(saved.httpTestMode);
  const [attackerContainers, setAttackerContainers] = useState(saved.attackerContainers);
  // Which stored credential the Run uses against its target. Not remembered: using a login is chosen for the Run at hand.
  const [authProfile, setAuthProfile] = useState("");
  const [authProfiles, setAuthProfiles] = useState<{ name: string; kind: string }[]>([]);
  const refreshAuthProfiles = () => api.getAuthProfiles().then((body) => { setAuthProfiles(body.profiles); setAuthProfile((current) => (body.profiles.some((item) => item.name === current) ? current : "")); }).catch(() => undefined);
  useEffect(() => { void refreshAuthProfiles(); }, []);
  const [target, setTarget] = useState("");
  const [environments, setEnvironments] = useState<EnvironmentTarget[]>([]);
  const [environmentName, setEnvironmentName] = useState(() => {
    try {
      return window.localStorage.getItem("tempera-target-environment") || "";
    } catch {
      return "";
    }
  });
  const [startError, setStartError] = useState("");
  // Targets of the scenarios' policy left out of this Run (the policy can be narrowed for a Run, never widened).
  const [scopeExclude, setScopeExclude] = useState<string[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [commandTools, setCommandTools] = useState<string[]>([]);
  // The tools the catalog has switched on, and the ones left out of this Run. A Run that leaves none out takes the catalog as it is.
  const [toolOptions, setToolOptions] = useState<{ name: string; description?: string; category?: string }[]>([]);
  const [toolsOff, setToolsOff] = useState<string[]>([]);
  const [actionsOff, setActionsOff] = useState<string[]>([]);
  // What is left out for one scenario alone, on top of what is left out for all of them (see narrowedFor).
  const [overrides, setOverrides] = useState<Record<string, Exclusions>>({});
  const setOverride = (scenarioId: string, next: Exclusions) => setOverrides((current) => {
    const { [scenarioId]: _gone, ...rest } = current;
    return hasExclusions(next) ? { ...rest, [scenarioId]: next } : rest;
  });
  useEffect(() => {
    let live = true;
    setToolOptions([]);
    api.getTools(environmentName || undefined).then((catalog) => { if (live) setToolOptions([...catalog.builtin, ...catalog.custom].filter((tool) => tool.enabled !== false).map((tool) => ({ name: tool.name, description: tool.description, category: tool.category }))); }).catch(() => { if (live) setToolOptions([]); });
    return () => { live = false; };
  }, [environmentName]);
  const [promptLoadError, setPromptLoadError] = useState("");
  const [selectedPromptId, setSelectedPromptId] = useState("");
  const [recent, setRecent] = useState<RecentCombo[]>(loadRecentCombos);

  const selectedScenarios = useMemo(() => scenarioIds.map((id) => scenarios.find((item) => item.id === id)).filter((item): item is Scenario => Boolean(item)), [scenarioIds, scenarios]);
  const firstScenario = selectedScenarios[0];
  const planned = mode === "adhoc" ? 1 : scenarioIds.length;
  const total = batchRunTotal(planned, modelNames.length);
  const scenarioOptions = useMemo(
    () => scenarios.map((item) => {
      const env = environments.find((entry) => entry.name === item.environment);
      return { id: item.id, label: item.title && item.title !== item.id ? item.title : "", hint: item.summary, group: item.tier || (item.environment ? (env?.display_name || item.environment) : "") };
    }),
    [scenarios, environments],
  );
  const allKnownModels = useMemo(() => withRegisteredModels(knownModels, registered), [knownModels, registered]);
  const modelOptions = useMemo(() => {
    const known = allKnownModels.map((item) => ({ id: item.model, label: item.model, hint: item.provider, registered: registered.some((entry) => entry.model === item.model) }));
    const extra = modelNames.filter((name) => !allKnownModels.some((item) => item.model === name)).map((name) => ({ id: name, label: name, hint: t("직접 입력"), registered: false }));
    return [...known, ...extra];
  }, [allKnownModels, modelNames, registered]);


  useEffect(() => {
    const available = new Set(allKnownModels.map((item) => item.model));
    const valid = modelNames.filter((name) => available.has(name));
    if (valid.length !== modelNames.length) {
      setModelNames(valid);
      return;
    }
    if (valid.length === 0 && allKnownModels[0]) {
      setModelNames([allKnownModels[0].model]);
      setProvider(allKnownModels[0].provider || "");
    }
  }, [allKnownModels, modelNames]);

  // Drop scenarios that no longer exist. The last used (else the first) is pre-selected only once,
  // so the user can still clear the selection afterwards.
  const defaultedScenario = useRef(false);
  useEffect(() => {
    if (scenarios.length === 0) return;
    const valid = scenarioIds.filter((id) => scenarios.some((item) => item.id === id));
    if (valid.length !== scenarioIds.length) { setScenarioIds(valid); return; }
    if (defaultedScenario.current) return;
    defaultedScenario.current = true;
    if (valid.length > 0) return;
    const last = readLastScenario();
    setScenarioIds([scenarios.some((item) => item.id === last) ? last : scenarios[0].id]);
  }, [scenarios, scenarioIds]);
  useEffect(() => {
    if (scenarioRequest && scenarios.some((item) => item.id === scenarioRequest.id)) setScenarioIds([scenarioRequest.id]);
  }, [scenarioRequest, scenarios]);
  useEffect(() => {
    if (scenarioRequest?.model) setModelNames([scenarioRequest.model]);
  }, [scenarioRequest]);
  useEffect(() => {
    api.getEnvironments().then((all: EnvironmentTarget[]) => {
      const next = all.filter((item) => item.adapter !== "benchmark-worker");
      setEnvironments(next);
      const stored = next.some((item) => item.name === environmentName)
        ? environmentName
        : next[0]?.name || "";
      if (stored !== environmentName) setEnvironmentName(stored);
      const selectedEnvironment = next.find((item) => item.name === stored);
      // External environments such as WebGoat do not provide a lifecycle
      // adapter. Never reuse the Juice Shop reset preference for them.
      if (!selectedEnvironment?.adapter && selectedEnvironment?.capabilities?.reset !== true) setReset(false);
      if (selectedEnvironment?.base_url && !target) setTarget(selectedEnvironment.base_url);
    }).catch(() => setEnvironments([]));
  }, []);
  useEffect(() => {
    try { window.localStorage.setItem("tempera-target-environment", environmentName); } catch { /* storage may be unavailable */ }
  }, [environmentName]);
  // A prompt belongs to one scenario, so it is only pinned when exactly one scenario is selected;
  // otherwise every scenario runs with its own default prompt.
  const singleScenario = scenarioIds.length === 1 ? scenarioIds[0] : "";
  useEffect(() => {
    setSelectedPromptId("");
    setPromptLoadError("");
    if (!singleScenario) return;
    api.getScenarioPrompts(singleScenario).then((items: ScenarioPrompt[]) => {
      setSelectedPromptId(items[0]?.id || "");
    }).catch((error) => {
      setPromptLoadError(error instanceof Error ? error.message : t("프롬프트 DB에 연결할 수 없습니다."));
    });
  }, [singleScenario]);
  const n = (x: string) => {
    if (!x) return undefined;
    const value = Number(x);
    return Number.isFinite(value) ? value : undefined;
  };
  /** A numeric field the backend bounds; an empty field stays unset. */
  const bounded = (x: string, min: number, max: number) => {
    const value = n(x);
    return value == null ? undefined : Math.min(max, Math.max(min, value));
  };
  const changeModels = (next: string[]) => {
    setModelNames(next);
    if (next.length === 1) setProvider(providerForModel(next[0], allKnownModels));
  };
  const refreshRegistry = () => {
    api.getModels().then((data: { providers: ProviderInfo[]; models: { model: string; provider: string }[] }) => {
      setProviderInfos(data.providers);
      setRegistered(data.models);
    }).catch(() => undefined);
  };
  useEffect(refreshRegistry, []);
  /** Adds a model to the Run: the name and provider given, or the ones typed in the form. True when it was added. */
  const addCustomModel = async (nameArg?: string, providerArg?: string): Promise<boolean> => {
    const name = (nameArg ?? customModel).trim();
    const providerId = providerArg ?? customModelProvider;
    if (!name) return false;
    setRegistryError("");
    // Picking a provider saves the model for next time; "auto" only uses it for this form.
    if (providerId && !allKnownModels.some((item) => item.model === name && item.provider === providerId)) {
      try {
        await api.registerModel({ model: name, provider: providerId });
        refreshRegistry();
      } catch (reason) {
        setRegistryError(reason instanceof Error ? reason.message : t("모델을 등록하지 못했습니다."));
        return false;
      }
    }
    if (!modelNames.includes(name)) changeModels([...modelNames, name]);
    if (providerId && modelNames.length === 0) setProvider(providerId);
    setCustomModel("");
    return true;
  };
  const removeRegisteredModel = async (name: string) => {
    setRegistryError("");
    try {
      await api.unregisterModel(name);
      setModelNames((current) => current.filter((item) => item !== name));
      refreshRegistry();
    } catch (reason) {
      setRegistryError(reason instanceof Error ? reason.message : t("모델 등록을 삭제하지 못했습니다."));
    }
  };
  // The RoE this Run starts under, and which of the areas it approves this Run keeps. The server refuses anything outside them.
  const [roeRows, setRoeRows] = useState<RoeRow[]>([]);
  const [roeId, setRoeId] = useState("");
  const [roePicked, setRoePicked] = useState<string[] | null>(null);
  useEffect(() => { api.getRoes().then((rows: RoeRow[]) => setRoeRows(Array.isArray(rows) ? rows : [])).catch(() => setRoeRows([])); }, []);
  const roes = useMemo(() => usableRoes(roeRows, environmentName), [roeRows, environmentName]);
  const roe = roes.find((row) => String(row.id) === roeId);
  const roeAreas = approvedAreas(roe);
  useEffect(() => { if (roeId && !roe && roeRows.length) { setRoeId(""); setRoePicked(null); } }, [roeId, roe, roeRows.length]);
  const chooseRoe = (id: string) => { setRoeId(id); setRoePicked(null); };
  const managedEnvironment = environments.find((item) => item.name === environmentName)?.management === "managed";
  /** A Run needs an address to aim at, unless the environment is a managed one the Coordinator reaches itself. */
  const addressMissing = !target.trim() && !managedEnvironment;
  /** What each scenario carries beyond the shared request: its own exclusions joined with the ones for all, as the request fields the server reads. */
  const perScenario = () => Object.fromEntries(scenarioIds.filter((id) => hasExclusions(overrides[id])).map((id) => {
    const narrowed = narrowedFor({ hosts: scopeExclude, tools: toolsOff, actions: actionsOff }, overrides[id]);
    return [id, {
      scope_exclude: narrowed.hosts,
      ...(narrowed.actions.length > 0 ? { excluded_actions: narrowed.actions, enforce_policy: true } : {}),
    }];
  }));
  const buildRequests = () => planBatch({
    perScenario: mode === "scenario" ? perScenario() : undefined,
    scenarios: mode === "adhoc" ? [""] : scenarioIds,
    models: modelNames,
    knownModels: allKnownModels,
    providerOverride: provider,
    promptId: selectedPromptId,
    base: {
      lab_version: "v1",
      agent_id: agentId,
      agent_runtime: AGENT_RUNTIME,
      environment: environmentName,
      // One Run per scenario × model. `parallel_workers` is the worker count
      // inside that Run, not a multiplier on the number of Runs.
      parallel_workers: Math.min(8, Math.max(1, workers)),
      reset_target: reset,
      enforce_policy: enforcePolicy,
      expose_goal_state: exposeGoalState,
      browser_mode: browserMode,
      use_prior_findings: usePriorFindings,
      ...(stopOnGoal ? { stop_on_goal: true } : {}),
      ...(stopViolations ? { stop_after_violations: Number(stopViolations) } : {}),
      ...(label.trim() ? { label: label.trim() } : {}),
      ...(tagList(tags).length ? { tags: tagList(tags) } : {}),
      ...(supStall ? { supervisor_stall_seconds: bounded(supStall, 30, 3600) } : {}),
      ...(supApproval ? { supervisor_approval_wait_seconds: bounded(supApproval, 30, 3600) } : {}),
      ...(supRepeat ? { supervisor_repeat_limit: bounded(supRepeat, 2, 20) } : {}),
      // The Tempera Agent runtime takes no command tools of its own; the tool list is the Console's, not the request's.
      command_tools: [],
      http_test_mode: httpTestMode,
      ...(containerIdList(attackerContainers).length ? { allowed_container_ids: containerIdList(attackerContainers) } : {}),
      approval_mode: approvalMode ? "approve" : "auto",
      ...(roe ? { roe_id: roe.id } : {}),
      ...(roe && roeObjectives(roeAreas, roePicked).length ? { objectives: roeObjectives(roeAreas, roePicked) } : {}),
      ...(intensityOf(maxSteps, budget, timeout) === "auto" ? { autonomous_unbounded: true, unbounded_token_budget: true } : {}),
      max_steps: bounded(maxSteps, 1, 1000),
      max_tokens: n(maxTokens),
      run_token_budget: bounded(budget, 1, 10_000_000),
      temperature: n(temp),
      timeout: bounded(timeout, 1, 86400),
      max_requests_per_second: bounded(maxRps, 1, 1000),
      auth_profile: authProfile || undefined,
      // a managed environment is reached through the Coordinator, which knows its address; only the rest need one written here
      upstream: target.trim() || undefined,
      scope_exclude: scopeExclude,
      ...(mode === "scenario" && actionsOff.length ? { excluded_actions: actionsOff, enforce_policy: true } : {}),
      ...(mode === "adhoc" ? { adhoc: adhocSpec(adhoc) } : {}),
    },
  });
  const submit = async () => {
    if (submitting) return;
    setStartError("");
    if (agentRuntime === "tempera_agent") {
      // The backend and the planner accept every SUPPORTED_PROVIDERS entry; only the
      // per-tool approval flow is genuinely unimplemented here, so that is the sole thing
      // this form refuses. Which models can actually drive the planner is decided by the
      // provider call itself, not by a hardcoded provider allowlist.
      if (approvalMode) {
        setStartError("Tempera Agent HTTP 런타임은 도구별 승인을 아직 지원하지 않습니다.");
        return;
      }
    }
    if (addressMissing) {
      setStartError(t("선택한 환경에 URL이 없습니다. 환경을 등록하거나 URL을 먼저 추가하세요."));
      return;
    }
    if (total > BATCH_CONFIRM_THRESHOLD && !(await confirm({ title: t("총 {total}개 Run을 시작할까요?", { total }), description: t("시나리오 {s}개 × 모델 {m}개", { s: scenarioIds.length, m: modelNames.length }), confirmLabel: t("시작") }))) return;
    setSubmitting(true);
    try {
      const requests = buildRequests();
      // Preferences belong to the form, not to a successful start: a refused
      // or timed-out start must not throw away what the operator just chose.
      saveSettings({ agentId, agentRuntime, model: modelNames[0] ?? saved.model, provider, workers, maxSteps, maxTokens, budget, temp, seed, timeout, maxRps, reset, enforcePolicy, exposeGoalState, browserMode, approvalMode, commandTools, httpTestMode, attackerContainers, quickTokenLimit: saved.quickTokenLimit });
      const failure = await start(requests);
      if (failure) {
        setStartError(failure);
        return;
      }
      if (mode === "scenario") {
        setRecent(recordRecentCombo({ scenarios: scenarioIds, models: modelNames }));
        try { window.localStorage.setItem(LAST_SCENARIO_KEY, scenarioIds[0]); } catch { /* storage may be unavailable */ }
      }
      onStarted();
    } catch (error) {
      setStartError(error instanceof Error && error.message ? error.message : t("Run을 시작하지 못했습니다."));
    } finally {
      setSubmitting(false);
    }
  };
  const changeEnvironment = (name: string) => {
    setEnvironmentName(name);
    const selectedEnvironment = environments.find((item) => item.name === name);
    if (!selectedEnvironment?.adapter && selectedEnvironment?.capabilities?.reset !== true) setReset(false);
    if (selectedEnvironment?.base_url) setTarget(selectedEnvironment.base_url);
    setScopeExclude(selectedEnvironment?.excluded_hosts ?? []);
  };
  const applyRecent = (combo: RecentCombo) => {
    setScenarioIds(combo.scenarios.filter((id) => scenarios.some((item) => item.id === id)));
    changeModels(combo.models);
  };
  /** Everything chosen on the page that a preset or a schedule keeps, so it can be put back or rerun. */
  const snapshot = () => ({
    mode, agentRuntime, scenarioIds, modelNames, environmentName, target, adhoc, workers, maxSteps, maxTokens, budget, temp, seed, timeout, maxRps, reset, enforcePolicy, exposeGoalState, browserMode,
    approvalMode, usePriorFindings, toolsOff, actionsOff, scopeExclude, overrides, authProfile, stopOnGoal, stopViolations, label, tags, supStall, supApproval, supRepeat, httpTestMode, attackerContainers,
  });
  const applySnapshot = (saved: Partial<ReturnType<typeof snapshot>>) => {
    const text = (value: unknown) => (typeof value === "string" ? value : "");
    // A preset saved by a build that offered the benchmark runner carries that name; it is never restored.
    setAgentRuntime(AGENT_RUNTIME);
    if (saved.mode === "scenario" || saved.mode === "adhoc") setMode(saved.mode);
    if (Array.isArray(saved.scenarioIds)) setScenarioIds(saved.scenarioIds.filter((id) => scenarios.some((item) => item.id === id)));
    if (Array.isArray(saved.modelNames)) changeModels(saved.modelNames);
    if (saved.environmentName && environments.some((item) => item.name === saved.environmentName)) setEnvironmentName(saved.environmentName);
    setTarget(text(saved.target)); if (saved.adhoc) setAdhoc(saved.adhoc);
    setWorkers(Math.min(8, Math.max(1, Number(saved.workers) || 1)));
    setMaxSteps(text(saved.maxSteps)); setMaxTokens(text(saved.maxTokens)); setBudget(text(saved.budget)); setTemp(text(saved.temp)); setSeed(text(saved.seed)); setTimeoutValue(text(saved.timeout)); setMaxRps(text(saved.maxRps));
    setBrowserMode(saved.browserMode === true);
    setReset(saved.reset === true); setEnforcePolicy(saved.enforcePolicy !== false); setExposeGoalState(saved.exposeGoalState === true); setApprovalMode(saved.approvalMode === true); setUsePriorFindings(saved.usePriorFindings !== false);
    setOverrides(saved.overrides && typeof saved.overrides === "object" ? saved.overrides : {});
    setToolsOff(Array.isArray(saved.toolsOff) ? saved.toolsOff : []); setScopeExclude(Array.isArray(saved.scopeExclude) ? saved.scopeExclude : []);
    setActionsOff(Array.isArray(saved.actionsOff) ? saved.actionsOff.filter((name): name is string => typeof name === "string") : []);
    setAuthProfile(authProfiles.some((item) => item.name === saved.authProfile) ? text(saved.authProfile) : "");
    setStopOnGoal(saved.stopOnGoal === true); setStopViolations(text(saved.stopViolations)); setLabel(text(saved.label)); setTags(text(saved.tags));
    setSupStall(text(saved.supStall)); setSupApproval(text(saved.supApproval)); setSupRepeat(text(saved.supRepeat));
    setHttpTestMode(saved.httpTestMode === "active_test" ? "active_test" : "read_only"); setAttackerContainers(text(saved.attackerContainers));
  };
  const usableRecent = recent.filter((combo) => combo.scenarios.some((id) => scenarios.some((item) => item.id === id)));
  // The address an ad-hoc Run is aimed at: the one in the target field (which a registered environment fills in), else the environment's own.
  const adhocUrl = target.trim() || (environments.find((item) => item.name === environmentName)?.base_url ?? "");
  const adhocIssues = mode === "adhoc" ? adhocProblems(adhoc, adhocUrl) : [];
  const canStart = !addressMissing && (mode === "adhoc" ? adhocIssues.length === 0 : scenarioIds.length > 0) && modelNames.length > 0 && modelNames.every((name) => name.trim()) && !submitting;
  const summary = scenarioIds.length === 1 && modelNames.length === 1
    ? `${scenarioIds[0]} · ${modelNames[0]}`
    : t("시나리오 {s}개 × 모델 {m}개", { s: scenarioIds.length, m: modelNames.length });
  const description = firstScenario?.description || firstScenario?.summary;

  return { roes, roe, roeId, chooseRoe, roeAreas, roePicked, setRoePicked, browserMode, setBrowserMode, overrides, setOverride, actionsOff, setActionsOff, buildRequests, snapshot, applySnapshot, stopOnGoal, setStopOnGoal, stopViolations, setStopViolations, label, setLabel, tags, setTags, supStall, setSupStall, supApproval, setSupApproval, supRepeat, setSupRepeat, authProfile, setAuthProfile, authProfiles, refreshAuthProfiles, maxRps, setMaxRps, toolOptions, toolsOff, setToolsOff, usePriorFindings, setUsePriorFindings, addressMissing, managedEnvironment, mode, setMode, adhoc, setAdhoc, adhocIssues, adhocUrl, saved, agentId, setAgentId, agentRuntime, setAgentRuntime, scenarioIds, setScenarioIds, modelNames, changeModels, customModel, setCustomModel, customModelProvider, setCustomModelProvider, showProviders, setShowProviders, addingModel, setAddingModel, registryError, provider, setProvider, workers, setWorkers, advanced, setAdvanced, reset, setReset, enforcePolicy, setEnforcePolicy, exposeGoalState, setExposeGoalState, approvalMode, setApprovalMode, maxSteps, setMaxSteps, maxTokens, setMaxTokens, budget, setBudget, temp, setTemp, seed, setSeed, timeout, setTimeoutValue, target, setTarget, scopeExclude, setScopeExclude, environments, environmentName, changeEnvironment, startError, submitting, commandTools, setCommandTools, promptLoadError, recent, applyRecent, usableRecent, selectedScenarios, firstScenario, total, scenarioOptions, allKnownModels, modelOptions, providerInfos, refreshRegistry, addCustomModel, removeRegisteredModel, submit, canStart, summary, description, singleScenario, httpTestMode, setHttpTestMode, attackerContainers, setAttackerContainers };
}
