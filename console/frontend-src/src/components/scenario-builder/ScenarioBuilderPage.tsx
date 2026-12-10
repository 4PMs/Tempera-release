import { t, useLang } from "@/i18n";
import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, Plus } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { api } from "../../api/client";
import { environmentScope, useEnvironment } from "../../app/environment";
import { Button } from "../ui/button";
import { confirm } from "../ui/confirm";
import { Input, Select, Textarea } from "../ui/input";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "../ui/shadcn/dialog";
import { toast } from "../ui/sonner";
import { FlowCanvas } from "./FlowCanvas";
import { FixButtons, StepPanel, type StepDoc } from "./StepPanel";
import type { Fix } from "./flowModel";
import { TechniqueLibrary } from "./TechniqueLibrary";
import { CatalogFacts } from "./CatalogFacts";
import { ScenarioPanel } from "./ScenarioPanel";
import { Fold, ProblemList, StepProperties, useFolds } from "./Inspector";
import { Segmented } from "../ui/segmented";
import { OWASP_IDS, attackOf, owaspCovered, owaspName, phaseOfTactic } from "./webTaxonomy";
import { ACTION_LABEL, checkRoe, decisionOf, pickRoe, stepVerdict, type RoeRecord } from "./roeCheck";
import { TEMPLATES, templateSteps } from "./templates";
import { techniqueRisk, useCweVectors } from "./weaknessInfo";
import { BAND_TEXT } from "./cvss";
import { DETECTS, IMPACTS, PHASES, ROLES, defaultImpact, detectOf, findingOf, impactOf, isGeneric, phaseLabel, roleLabel, roleOf, techniqueMeta, threatOf, withRole, withTag } from "./techniqueMeta";
import type { Technique } from "./TechniqueChooser";
import { publishable, validateFlow } from "./flowModel";
import type { Scenario } from "../scenario/types";
import { Popover } from "../ui/popover";
import { catalogSteps, type CatalogDetail } from "./catalogModel";
import { builderText } from "./catalogCopy";

type Step = StepDoc & { asset_id?: string; label?: string; code?: string; column?: number };
type Document = { title: string; objective: string; reach_criteria: string; detection_criteria: string; success_criteria: string; technique_id: string; variant_id: string; entry_asset_id: string; goal_asset_id: string; steps: Step[] };
type Draft = { id: string; environment_id: string; document: Document; updated_at: string };
type Level = "" | "ok" | "warning" | "error";
const SHARED_ENVIRONMENT = "__shared__";

const empty = (): Document => ({ title: "", objective: "", reach_criteria: "", detection_criteria: "", success_criteria: "", technique_id: "", variant_id: "", entry_asset_id: "", goal_asset_id: "", steps: [] });
const normalize = (raw: Document, legacy = false): Document => {
  let source = raw.entry_asset_id || "";
  const migrateGlobalTechnique = legacy && !(raw.steps || []).some((step) => "technique_id" in step);
  const steps = (raw.steps || []).map((step, index) => {
    const destination = step.to_asset_id || step.asset_id || "";
    const normalized = { ...step, from_asset_id: step.from_asset_id || source, to_asset_id: destination, asset_id: destination,
      technique_id: step.technique_id ?? (migrateGlobalTechnique && index === 0 ? raw.technique_id || "" : ""),
      variant_id: step.variant_id ?? (migrateGlobalTechnique && index === 0 ? raw.variant_id || "" : ""),
      phase: step.phase || "Execution", tags: step.tags || [], requirements: step.requirements || "" };
    source = destination;
    return normalized;
  });
  return { ...empty(), ...raw, steps, goal_asset_id: raw.goal_asset_id || (legacy ? source : ""),
    reach_criteria: raw.reach_criteria || (legacy ? raw.success_criteria || "" : ""), detection_criteria: raw.detection_criteria || "" };
};
const Message = ({ children, action }: { children: string; action?: { label: string; run: () => void } }) => (
  <main className="grid min-h-0 flex-1 place-items-center p-6"><div className="flex max-w-md flex-col items-center gap-3 text-center text-sm"><p className="m-0 text-muted-foreground">{children}</p>{action && <Button onClick={action.run}>{action.label}</Button>}</div></main>
);
const Field = ({ label, children, className }: { label: string; children: React.ReactNode; className?: string }) => <div className={className}><label className="mb-1 block text-xs font-medium text-muted-foreground">{label}</label>{children}</div>;

export function ScenarioBuilderPage({ environmentId, draftId, scenarioId, clone = false, scenarios, scenariosLoading, onBack: _onBack, onDraft }: { environmentId?: string; draftId?: string; scenarioId?: string; clone?: boolean; scenarios: Scenario[]; scenariosLoading: boolean; onBack: () => void; onDraft: (environmentId: string, draftId: string) => void }) {
  const selectedEnvironment = useEnvironment().environment;
  const lang = useLang();
  const targetId = environmentId || (selectedEnvironment && selectedEnvironment !== "__all__" ? selectedEnvironment : "");
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [draftEnvironmentId, setDraftEnvironmentId] = useState<string | null>(null);
  const [techniques, setTechniques] = useState<Technique[]>([]);
  const [document, setDocument] = useState<Document>(empty);
  const [selectedStepId, setSelectedStepId] = useState<string | null>(null);
  const [currentDraftId, setCurrentDraftId] = useState<string | null>(draftId || null);
  const [saved, setSaved] = useState(true);
  const [saving, setSaving] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [libraryOpen, setLibraryOpen] = useState(true);
  const [viewMode, setViewMode] = useState<"graph" | "table">("graph");
  const [editingId, setEditingId] = useState<string | null>(null);
  const folds = useFolds();
  const [phaseFilter, setPhaseFilter] = useState("");
  const [levelFilter, setLevelFilter] = useState<Level>("");
  const [query, setQuery] = useState("");
  const [catalogId, setCatalogId] = useState<string | null>(scenarioId ?? null);
  const [preferCatalog, setPreferCatalog] = useState(true);
  // Coming from the scenario list: the scenario it named is opened, and `clone` turns it into a draft as soon as it has loaded.
  const cloned = useRef<string | null>(null);
  useEffect(() => { if (scenarioId) { setCatalogId(scenarioId); cloned.current = null; } }, [scenarioId]);
  const catalog = scenarios;
  const activeCatalogId = catalogId || (preferCatalog && !draftId && !currentDraftId ? catalog[0]?.id : null) || null;
  const catalogMode = !!activeCatalogId;
  const [catalogDetail, setCatalogDetail] = useState<CatalogDetail | null>(null);
  useEffect(() => {
    setCatalogDetail(null); setSelectedStepId(null);
    if (!activeCatalogId) return undefined;
    let live = true;
    api.getScenario(activeCatalogId).then((detail: CatalogDetail) => { if (live) setCatalogDetail(detail); }).catch(() => { if (live) setError(t("시나리오 정보를 불러오지 못했습니다.")); });
    return () => { live = false; };
  }, [activeCatalogId]);
  /** A registered scenario has stages with a name and a condition, not techniques: each stage is a step in its own column, the condition its verdict criterion. */
  const catalogDoc = useMemo((): Document => {
    const stages = catalogDetail ? catalogSteps(catalogDetail) : [];
    const blank = { from_asset_id: "", to_asset_id: "", technique_id: "", variant_id: "", tags: [] as string[], description: "", requirements: "" };
    const steps: Step[] = stages.length > 0
      ? stages.map((stage, index) => ({ ...blank, id: stage.id, name: builderText(stage.name), label: builderText(stage.name), code: t("등록된 공격 단계"), column: index, phase: "", observation: JSON.stringify(stage.condition, null, 2) }))
      : (catalogDetail?.taxonomy?.attack ?? []).map((item) => ({ ...blank, id: `attack-${item.id}`, name: item.name ?? item.id, label: builderText(item.name ?? item.id), code: item.id, phase: phaseOfTactic(item.tactic_id), observation: "" }));
    return { ...empty(), title: builderText(catalogDetail?.title ?? catalogDetail?.id ?? ""), objective: catalogDetail?.document?.goal?.description ?? "", steps };
  }, [catalogDetail, lang]);
  const view = catalogMode ? catalogDoc : document;
  const vectors = useCweVectors();
  // The engagement's approved RoE for this environment: every step is held to it, as the Run will be.
  const [roes, setRoes] = useState<RoeRecord[] | null>(null);
  useEffect(() => { let live = true; (api.getRoes() as Promise<RoeRecord[]>).then((items) => { if (live) setRoes(Array.isArray(items) ? items : []); }).catch(() => { if (live) setRoes([]); }); return () => { live = false; }; }, []);
  const roe = useMemo(() => pickRoe(roes ?? [], targetId), [roes, targetId]);
  // What a registered scenario has done so far: its Runs, counted by what they showed.
  const [catalogRuns, setCatalogRuns] = useState<Array<{ goal_success?: boolean | null; roe_compliant?: boolean | null; status?: string | null }> | null>(null);
  const catalogScope = environmentScope(selectedEnvironment);
  useEffect(() => {
    setCatalogRuns(null);
    if (!activeCatalogId) return undefined;
    let live = true;
    (api.getRuns(activeCatalogId, catalogScope) as Promise<Array<{ goal_success?: boolean | null; roe_compliant?: boolean | null; status?: string | null }>>).then((runs) => { if (live) setCatalogRuns(Array.isArray(runs) ? runs : []); }).catch(() => { if (live) setCatalogRuns([]); });
    return () => { live = false; };
  }, [activeCatalogId, catalogScope]);
  const [checked, setChecked] = useState<Set<string>>(new Set());
  const fileInput = useRef<HTMLInputElement>(null);
  const loadDrafts = () => Promise.all([...new Set([SHARED_ENVIRONMENT, targetId].filter(Boolean))].map((id) => api.getScenarioDrafts(id))).then((groups: Draft[][]) => [...new Map(groups.flat().map((item) => [item.id, item])).values()]);

  useEffect(() => { if (catalogMode || (scenariosLoading && !draftId)) return; let live = true; api.getScenarioTechniques().then((items: Technique[]) => { if (live) setTechniques(items.filter((item) => isGeneric(item.id))); }).catch(() => { if (live) setError(t("공격 기법 목록을 불러오지 못했습니다.")); }); return () => { live = false; }; }, [catalogMode, scenariosLoading, draftId]);
  useEffect(() => {
    let live = true;
    if (catalogMode) {
      setLoading(false); setError("");
      loadDrafts().then((items) => { if (live) setDrafts(items); }).catch(() => { if (live) setError(t("초안 목록을 불러오지 못했습니다.")); });
      return () => { live = false; };
    }
    if (!draftId && !currentDraftId) {
      setLoading(false); setError("");
      loadDrafts().then((items) => { if (live) setDrafts(items); }).catch((reason: Error) => { if (live) setError(reason.message); });
      return () => { live = false; };
    }
    if (scenariosLoading && !draftId) return;
    setLoading(true); setError(""); setCurrentDraftId(draftId || null); setSelectedStepId(null);
    Promise.all([loadDrafts(), draftId ? api.getScenarioDraft(draftId) : Promise.resolve(null)])
      .then(([items, draft]: [Draft[], Draft | null]) => {
        if (!live) return;
        // The draft is kept under the environment it was made in, but its steps name techniques and layers of a web application, not that environment's machines.
        setDrafts(items); setDraftEnvironmentId(draft?.environment_id ?? null); setDocument(normalize(draft?.document || empty(), Boolean(draft))); setSaved(true); setLibraryOpen(!draft || (draft.document.steps ?? []).length === 0);
      }).catch((reason: Error) => { if (live) setError(reason.message); }).finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, [targetId, draftId, catalogMode, scenariosLoading]);

  const techniqueNames = useMemo(() => Object.fromEntries(techniques.map((item) => [item.id, builderText(item.label)])), [techniques, lang]);
  const flowSteps = (steps: Step[]) => steps.map((step) => ({ ...step, role: roleOf(step.tags), impact: impactOf(step.tags) }));
  const problems = useMemo(() => (catalogMode ? [] : [...validateFlow(flowSteps(document.steps)).filter((problem) => problem.code !== "no-steps"), ...checkRoe(flowSteps(document.steps), roe)].sort((a, b) => Number(b.level === "error") - Number(a.level === "error"))), [document.steps, catalogMode, lang, roe]);
  const errors = problems.filter((problem) => problem.level === "error");
  // What the whole scenario still needs besides its steps: a name, an objective and how it is judged.
  const missing = [!document.title.trim() && t("시나리오 이름"), !document.objective.trim() && t("시나리오 목표"), !document.reach_criteria.trim() && t("도달 판정 기준"), !document.detection_criteria.trim() && t("탐지 판정 기준")].filter((item): item is string => Boolean(item));
  const selectedStep = view.steps.find((step) => step.id === selectedStepId);
  const editingStep = view.steps.find((step) => step.id === editingId);

  // Edits can be taken back: every change keeps the document it replaced (Ctrl+Z), and a step taken back can be done again (Ctrl+Shift+Z).
  const past = useRef<Document[]>([]);
  const future = useRef<Document[]>([]);
  const change = (patch: Partial<Document>) => { past.current = [...past.current.slice(-49), document]; future.current = []; setDocument((current) => normalize({ ...current, ...patch })); setSaved(false); };
  const undoEdit = () => { const previous = past.current.pop(); if (!previous) return; future.current.push(document); setDocument(previous); setSaved(false); setSelectedStepId(null); };
  const redoEdit = () => { const next = future.current.pop(); if (!next) return; past.current.push(document); setDocument(next); setSaved(false); setSelectedStepId(null); };
  useEffect(() => { past.current = []; future.current = []; setChecked(new Set()); }, [draftId, targetId]);
  const changeStep = (id: string, patch: Partial<Step>) => change({ steps: document.steps.map((item) => item.id === id ? { ...item, ...patch } : item) });
  /** A technique joins the end of the chain in the tactic and against the layer it usually belongs to; the author can change both. */
  const addTechnique = (technique: Technique, evidence?: string) => {
    const meta = techniqueMeta(technique.id, technique.label);
    const id = crypto.randomUUID();
    const step: Step = { id, name: technique.label, from_asset_id: "", to_asset_id: "", asset_id: "", technique_id: technique.id, variant_id: "", phase: meta.phase, tags: (() => { const base = withTag(withRole([], meta.role), "impact:", defaultImpact(technique.id)); if (!evidence) return base; const [kind, ...rest] = evidence.split(":"); return withTag(base, `${kind}:`, rest.join(":")); })(), description: "", observation: "", requirements: "" };
    change({ steps: [...document.steps, step] });
    setSelectedStepId(id);
  };
  const moveStep = (id: string, direction: -1 | 1) => {
    const index = document.steps.findIndex((item) => item.id === id);
    const target = index + direction;
    if (index < 0 || target < 0 || target >= document.steps.length) return;
    const next = [...document.steps];
    [next[index], next[target]] = [next[target]!, next[index]!];
    change({ steps: next });
  };
  const bulk = (patch: (step: Step) => Partial<Step>) => change({ steps: document.steps.map((step) => (checked.has(step.id) ? { ...step, ...patch(step) } : step)) });
  const toggleChecked = (id: string) => setChecked((current) => { const next = new Set(current); if (!next.delete(id)) next.add(id); return next; });
  const removeChecked = async () => {
    const accepted = await confirm({ title: t("{n}개 공격 단계를 삭제할까요?", { n: checked.size }), confirmLabel: t("삭제"), destructive: true });
    if (!accepted) return;
    change({ steps: document.steps.filter((step) => !checked.has(step.id)) }); setChecked(new Set()); setSelectedStepId(null);
  };
  /** A template joins the end of the chain, so it never takes away what is already there. */
  const applyTemplate = (template: (typeof TEMPLATES)[number]) => {
    const { steps, skipped } = templateSteps(template, new Set(techniques.map((item) => item.id)), (id) => techniqueNames[id] ?? id);
    change({ title: document.title || template.title, objective: document.objective || template.objective, steps: [...document.steps, ...steps] });
    setChecked(new Set()); setSelectedStepId(steps[0]?.id ?? null);
    if (skipped > 0) toast.info(t("기법 라이브러리에 없는 공격 기법 {n}개는 제외했습니다.", { n: skipped }));
  };
  const saveAsCopy = () => { change({ title: document.title ? t("{name} (복사)", { name: document.title }) : "" }); setCurrentDraftId(null); toast.success(t("복사본으로 편집합니다. 저장하면 새 시나리오가 됩니다.")); };
  const cloneCatalog = () => {
    const steps: Step[] = catalogDoc.steps.map((step) => ({ id: crypto.randomUUID(), name: step.name, from_asset_id: "", to_asset_id: "", asset_id: "", technique_id: "", variant_id: "", phase: "Execution", tags: withRole([], "web"), description: "", observation: step.observation, requirements: "" }));
    setCatalogId(null); setPreferCatalog(false); setCurrentDraftId(null); setSelectedStepId(null);
    past.current = []; future.current = [];
    setDocument({ ...empty(), title: t("{name} (복사)", { name: catalogDoc.title }), objective: catalogDoc.objective, steps }); setSaved(false);
    toast.success(t("등록된 시나리오를 초안으로 복제했습니다. 공격 단계마다 공격 기법을 고르세요."));
  };
  useEffect(() => {
    if (clone && scenarioId && catalogDetail?.id === scenarioId && cloned.current !== scenarioId) { cloned.current = scenarioId; cloneCatalog(); }
  });
  const exportJson = () => {
    const url = URL.createObjectURL(new Blob([JSON.stringify({ kind: "tempera-scenario", version: 1, document }, null, 2)], { type: "application/json" }));
    const link = Object.assign(globalThis.document.createElement("a"), { href: url, download: `${(document.title || "scenario").replace(/[^\w가-힣-]+/g, "-")}.json` });
    link.click(); URL.revokeObjectURL(url);
  };
  const importJson = async (file: File | undefined) => {
    if (!file) return;
    try {
      const parsed = JSON.parse(await file.text()) as { kind?: string; document?: Document };
      if (parsed.kind !== "tempera-scenario" || !Array.isArray(parsed.document?.steps)) throw new Error("shape");
      change({ ...empty(), ...parsed.document, steps: parsed.document!.steps.map((step) => ({ ...step, id: crypto.randomUUID() })) });
      setChecked(new Set()); setSelectedStepId(null); toast.success(t("시나리오를 불러왔습니다."));
    } catch { toast.error(t("시나리오 파일이 아닙니다.")); }
  };
  const applyFix = (id: string, fix: Fix) => {
    if (fix.kind === "role") { changeStep(id, { tags: withRole(document.steps.find((step) => step.id === id)?.tags ?? [], fix.role) }); return; }
    const index = document.steps.findIndex((step) => step.id === id);
    if (index < 0) return;
    const next = [...document.steps];
    const [moved] = next.splice(index, 1);
    next.splice(fix.to, 0, moved!);
    change({ steps: next });
  };
  const [dragId, setDragId] = useState<string | null>(null);
  /** A row dropped on another takes its place: the table is the order. */
  const reorderTo = (id: string, to: number) => {
    const from = document.steps.findIndex((step) => step.id === id);
    if (from < 0 || from === to) return;
    const next = [...document.steps];
    const [moved] = next.splice(from, 1);
    next.splice(to, 0, moved!);
    change({ steps: next });
  };
  const duplicateStep = (id: string) => {
    const index = document.steps.findIndex((item) => item.id === id);
    if (index < 0) return;
    const copy: Step = { ...document.steps[index]!, id: crypto.randomUUID(), tags: [...document.steps[index]!.tags] };
    const steps = [...document.steps];
    steps.splice(index + 1, 0, copy);
    change({ steps });
    setSelectedStepId(copy.id);
  };
  const removeStep = async (id: string) => {
    const step = document.steps.find((item) => item.id === id);
    if (!step) return;
    const accepted = await confirm({ title: t("공격 단계를 삭제할까요?"), description: techniqueNames[step.technique_id] ?? (step.technique_id || t("공격 기법을 고르세요")), confirmLabel: t("삭제"), destructive: true });
    if (!accepted) return;
    change({ steps: document.steps.filter((item) => item.id !== id) });
    if (selectedStepId === id) setSelectedStepId(null);
    if (editingId === id) setEditingId(null);
  };
  const save = async (notify = true): Promise<Draft | null> => {
    const saveEnvironmentId = draftEnvironmentId || SHARED_ENVIRONMENT;
    const id = currentDraftId || crypto.randomUUID(); setSaving(true); setError("");
    const payload = { ...document, success_criteria: `공격 도달: ${document.reach_criteria}\n탐지: ${document.detection_criteria}` };
    try {
      const result: Draft = await api.saveScenarioDraft(id, { environment_id: saveEnvironmentId, document: payload });
      // A server that predates the step fields drops them: keep what was typed and say so, rather than let the reply erase it.
      const typed = payload.steps.some((step: Step) => step.tool || step.payload || step.target || step.cleanup || step.auth_state);
      const kept = !typed || result.document.steps.every((step) => "tool" in step);
      if (!kept) toast.warning(t("서버가 단계의 도구·페이로드·정리 방법을 저장하지 못했습니다. 서버를 다시 시작한 뒤 저장하세요."));
      setDocument(kept ? normalize(result.document) : document); setCurrentDraftId(id); setDraftEnvironmentId(result.environment_id); setSaved(kept); setDrafts((current) => [result, ...current.filter((item) => item.id !== id)]);
      if (!currentDraftId) onDraft(result.environment_id === SHARED_ENVIRONMENT ? "" : targetId, id);
      if (notify) toast.success(t("초안을 저장했습니다."));
      return result;
    } catch (reason) { setError(reason instanceof Error ? reason.message : t("초안을 저장하지 못했습니다.")); return null; }
    finally { setSaving(false); }
  };
  /** Saving the scenario is what makes it usable by a Run: it is checked first, then published to the catalogue. */
  const saveScenario = async () => {
    if (errors.length > 0) { toast.error(t("실행할 수 없는 공격 단계가 있습니다. 오른쪽 검증 목록을 확인하세요.")); return; }
    if (!publishable(document.steps)) { toast.error(t("모든 공격 단계에 공격 기법, 공격 절차, 단계 판정 기준이 필요합니다.")); return; }
    if (missing.length > 0) { setSelectedStepId(null); toast.error(t("{items}을 입력하세요.", { items: missing.join(", ") })); return; }
    const draft = await save(false);
    if (!draft) return;
    setSaving(true); setError("");
    try {
      const published = await api.publishScenarioDraft(draft.id) as { id: string };
      toast.success(t("시나리오를 저장했습니다. Run 시작에서 고를 수 있습니다. ({id})", { id: published.id }));
    } catch (reason) {
      const message = reason instanceof Error ? reason.message : t("시나리오를 저장하지 못했습니다.");
      setError(message); toast.error(message);
    } finally { setSaving(false); }
  };
  const openDraft = (id: string) => {
    if (!id) { setCurrentDraftId(null); setDraftEnvironmentId(null); setDocument(empty()); setSelectedStepId(null); setSaved(true); onDraft("", ""); return; }
    setSelectedStepId(null); onDraft(targetId, id);
  };

  const selectSource = async (value: string) => {
    if (!saved && !(await confirm({ title: t("저장하지 않은 변경 사항이 사라집니다. 계속할까요?"), confirmLabel: t("계속"), destructive: true }))) return;
    setPreferCatalog(false);
    setSelectedStepId(null);
    if (value.startsWith("catalog:")) {
      setCatalogId(value.slice(8)); setCurrentDraftId(null); setSaved(true);
      onDraft(targetId, "");
    } else {
      setCatalogId(null);
      openDraft(value.startsWith("draft:") ? value.slice(6) : "");
    }
  };

  // Keyboard first, as an operator works: Ctrl+S saves, Ctrl+Z undoes, the arrow keys walk the steps, Alt with them reorders, Ctrl+D duplicates, Delete removes.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const typing = Boolean(target && (["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName) || target.isContentEditable));
      const mod = event.ctrlKey || event.metaKey;
      const key = event.key.toLowerCase();
      if (catalogMode) return;
      if (mod && key === "s") { event.preventDefault(); void save(); return; }
      if (typing) return;
      if (mod && key === "z") { event.preventDefault(); if (event.shiftKey) redoEdit(); else undoEdit(); return; }
      const index = document.steps.findIndex((step) => step.id === selectedStepId);
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        const direction = event.key === "ArrowDown" ? 1 : -1;
        event.preventDefault();
        if (event.altKey && index >= 0) moveStep(selectedStepId!, direction);
        else { const next = index < 0 ? undefined : document.steps[index + direction]; if (next) setSelectedStepId(next.id); }
      } else if (mod && key === "d" && index >= 0) { event.preventDefault(); duplicateStep(selectedStepId!); }
      else if ((event.key === "Delete" || event.key === "Backspace") && index >= 0) { event.preventDefault(); void removeStep(selectedStepId!); }
      else if (event.key === "Enter" && index >= 0) { event.preventDefault(); setEditingId(selectedStepId); }
      else if (event.key === "Escape") { if (libraryOpen) setLibraryOpen(false); else setSelectedStepId(null); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  if (loading && !catalogMode) return <Message>{t("시나리오 조립 화면을 불러오는 중…")}</Message>;

  const readOnly = catalogMode;
  const problemsOf = (id: string) => problems.filter((problem) => problem.stepId === id);
  const levelOf = (id: string): Level => { const own = problemsOf(id); return own.some((problem) => problem.level === "error") ? "error" : own.length ? "warning" : "ok"; };
  const rows = view.steps.map((step, index) => ({ step, index, level: levelOf(step.id) })).filter(({ step, level }) =>
    (!phaseFilter || (step.phase || "Execution") === phaseFilter) && (!levelFilter || level === levelFilter)
    && (!query.trim() || `${step.label ?? techniqueNames[step.technique_id] ?? step.technique_id} ${step.name}`.toLowerCase().includes(query.trim().toLowerCase())));
  const dot = (level: Level) => <i className={cn("size-2 shrink-0 rounded-full", level === "error" ? "bg-destructive-solid" : "bg-muted-foreground/40")} aria-hidden />;
  const th = "px-2 font-medium";
  return (
    <main className="flex min-h-0 w-full min-w-0 flex-1 flex-col !max-w-none overflow-hidden !p-0 bg-background" aria-label={t("시나리오 조립")}>
      <div className="flex min-h-12 flex-wrap items-center gap-2 border-b border-border bg-background px-4 py-2">
        {catalogMode ? <span className="flex min-w-0 max-w-xl items-baseline gap-2"><span className="shrink-0 font-mono text-xs text-muted-foreground">{activeCatalogId}</span><span className="truncate text-sm font-medium">{catalogDoc.title}</span></span> : <Input className="w-72" value={activeCatalogId ? builderText(catalog.find((item) => item.id === activeCatalogId)?.title || catalog.find((item) => item.id === activeCatalogId)?.summary || activeCatalogId) : document.title} maxLength={200} placeholder={t("시나리오 이름")} aria-label={t("시나리오 이름")} onChange={(event) => change({ title: event.target.value })} />}
        <Popover align="start" className="w-80 p-1" trigger={({ toggle }) => <Button variant="outline" size="icon" aria-label={t("이 환경의 시나리오")} title={t("이 환경의 시나리오")} onClick={toggle}><ChevronDown className="size-4" /></Button>}>
          {(close) => (
            <div role="menu" className="max-h-80 overflow-y-auto text-sm">
              <button type="button" role="menuitem" onClick={() => { close(); selectSource(""); }} className="flex w-full items-center border-0 bg-transparent px-3 py-2 text-left text-sm text-foreground shadow-none outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring">{t("새 시나리오")}</button>
              {catalog.length > 0 && <p className="m-0 px-3 pb-1 pt-2 text-xs text-muted-foreground">{t("등록된 시나리오")}</p>}
              {catalog.map((item) => <button key={item.id} type="button" role="menuitem" onClick={() => { close(); selectSource(`catalog:${item.id}`); }} className={cn("flex w-full items-baseline gap-2 border-0 bg-transparent px-3 py-2 text-left text-sm text-foreground shadow-none outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring", activeCatalogId === item.id && "bg-accent")}><span className="shrink-0 font-mono text-xs text-muted-foreground">{item.id}</span><span className="truncate">{builderText(item.title || item.summary || "")}</span></button>)}
              {drafts.length > 0 && <p className="m-0 px-3 pb-1 pt-2 text-xs text-muted-foreground">{t("초안")}</p>}
              {drafts.map((item) => <button key={item.id} type="button" role="menuitem" onClick={() => { close(); selectSource(`draft:${item.id}`); }} className={cn("flex w-full items-center border-0 bg-transparent px-3 py-2 text-left text-sm text-foreground shadow-none outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring", currentDraftId === item.id && "bg-accent")}>{item.document.title || t("이름 없는 초안")}</button>)}
            </div>
          )}
        </Popover>
        {catalogMode && <span className="text-xs text-muted-foreground">{t("등록된 시나리오 · 보기")}</span>}
        <div className="ml-auto flex flex-wrap items-center gap-2">
          {catalogMode && <Button variant="outline" onClick={cloneCatalog}>{t("초안으로 복제")}</Button>}
          {!catalogMode && <>
            <Popover align="end" className="w-80 p-1" trigger={({ toggle }) => <Button variant="outline" size="icon" aria-label={t("더 보기")} onClick={toggle}>⋯</Button>}>
              {(close) => <div role="menu" className="text-sm">
                <button type="button" role="menuitem" onClick={() => { close(); saveAsCopy(); }} className="flex w-full border-0 bg-transparent px-3 py-2 text-left text-sm text-foreground shadow-none outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring">{t("복사본으로 편집")}</button>
                <button type="button" role="menuitem" onClick={() => { close(); exportJson(); }} className="flex w-full border-0 bg-transparent px-3 py-2 text-left text-sm text-foreground shadow-none outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring">{t("JSON으로 내보내기")}</button>
                <button type="button" role="menuitem" onClick={() => { close(); fileInput.current?.click(); }} className="flex w-full border-0 bg-transparent px-3 py-2 text-left text-sm text-foreground shadow-none outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring">{t("JSON 불러오기")}</button>
                <div className="my-1 border-t border-border" />
                <p className="m-0 px-3 pb-1 pt-1 text-xs text-muted-foreground">{t("단축키")}</p>
                <dl className="m-0 grid grid-cols-[auto_1fr] items-center gap-x-4 gap-y-1.5 px-3 pb-2">
                  {([["Ctrl+S", "초안 저장"], ["Ctrl+Z", "실행 취소"], ["Ctrl+Shift+Z", "다시 실행"], ["↑ ↓", "공격 단계 이동"], ["Alt+↑ ↓", "공격 단계 순서 바꾸기"], ["Ctrl+D", "공격 단계 복제"], ["Delete", "공격 단계 삭제"], ["Esc", "선택 해제"]] as const).map(([keys, action]) => <div key={keys} className="contents"><dt><kbd className="rounded border border-border bg-muted px-1.5 py-0.5 font-mono text-xs">{keys}</kbd></dt><dd className="m-0 text-muted-foreground">{t(action)}</dd></div>)}
                </dl>
              </div>}
            </Popover>
            <input ref={fileInput} type="file" accept="application/json,.json" hidden onChange={(event) => { void importJson(event.target.files?.[0]); event.target.value = ""; }} />
            <Button variant="outline" disabled={saving} onClick={() => void save()}>{t("초안 저장")}</Button>
            <Button disabled={saving} onClick={() => void saveScenario()}>{t("시나리오 저장")}</Button>
          </>}
        </div>
      </div>
      {error && <div role="alert" className="border-b border-border bg-card px-4 py-2 text-sm text-destructive">{error}</div>}

      <div className="flex min-h-0 flex-1">
        <div className="relative flex min-h-0 min-w-0 flex-1 flex-col">
          <div className="flex h-12 shrink-0 items-center gap-2 border-b border-border bg-card px-4">
            <Segmented<"graph" | "table"> size="sm" label={t("보기")} value={viewMode} onChange={setViewMode} options={[{ value: "graph", label: t("그래프") }, { value: "table", label: t("표") }]} />
            {!readOnly && <Button variant="outline" aria-pressed={viewMode === "graph" && libraryOpen} onClick={() => { if (viewMode === "table") { setViewMode("graph"); setLibraryOpen(true); } else setLibraryOpen((open) => !open); }}><Plus className="size-4" />{t("공격 기법 추가")}</Button>}
            <span className="ml-auto text-xs tabular-nums text-muted-foreground">{t("공격 단계 {n}개", { n: view.steps.length })}</span>
          </div>
          {!readOnly && viewMode === "graph" && libraryOpen && <div className="absolute left-4 top-14 z-30 flex h-[min(34rem,calc(100%-4.5rem))] w-[24rem] flex-col overflow-hidden rounded-lg border border-border bg-card shadow-lg"><TechniqueLibrary techniques={techniques} environment={targetId} after={document.steps.length ? roleOf(document.steps[document.steps.length - 1]!.tags) : undefined} onAdd={addTechnique} onTemplate={applyTemplate} onClose={() => setLibraryOpen(false)} /></div>}
          {viewMode === "graph"
            ? <section className="min-h-0 flex-1" aria-label={t("공격 흐름")}>
              {readOnly && !catalogDetail ? <p className="m-0 grid h-full place-items-center text-sm text-muted-foreground">{t("불러오는 중")}</p>
                : <FlowCanvas title={view.title} steps={flowSteps(view.steps)} selectedStepId={selectedStepId} problems={problems} techniqueNames={techniqueNames} emptyHint={readOnly ? undefined : t("공격 기법 추가를 눌러 기법이나 템플릿을 골라 시작하세요")} onSelectStep={setSelectedStepId} onOpenStep={setEditingId} />}
            </section>
            : <>
        <section className="min-h-0 min-w-0 flex-1 overflow-auto" aria-label={t("공격 단계")}>
          {!readOnly && (checked.size > 0 ? (
            <div className="sticky top-0 z-20 flex h-12 flex-wrap items-center gap-2 border-b border-border bg-card px-4 text-sm">
              <span className="mr-2 tabular-nums">{t("{n}개 선택", { n: checked.size })}</span>
              <Select value="" aria-label={t("전술")} className="w-40" onChange={(event) => event.target.value && bulk(() => ({ phase: event.target.value }))}><option value="">{t("전술 바꾸기")}</option>{PHASES.map((phase) => <option key={phase} value={phase}>{phaseLabel(phase)}</option>)}</Select>
              <Select value="" aria-label={t("공격 대상")} className="w-36" onChange={(event) => event.target.value && bulk((step) => ({ tags: withTag(step.tags, "role:", event.target.value) }))}><option value="">{t("공격 대상 바꾸기")}</option>{ROLES.map((item) => <option key={item.id} value={item.id}>{t(item.label)}</option>)}</Select>
              <Select value="" aria-label={t("영향 수준")} className="w-36" onChange={(event) => event.target.value && bulk((step) => ({ tags: withTag(step.tags, "impact:", event.target.value) }))}><option value="">{t("영향 수준 바꾸기")}</option>{IMPACTS.map((item) => <option key={item.id} value={item.id}>{t(item.label)}</option>)}</Select>
              <Select value="" aria-label={t("기대 탐지")} className="w-36" onChange={(event) => event.target.value && bulk((step) => ({ tags: withTag(step.tags, "detect:", event.target.value) }))}><option value="">{t("기대 탐지 바꾸기")}</option>{DETECTS.map((item) => <option key={item.id} value={item.id}>{t(item.label)}</option>)}</Select>
              <Button variant="ghost" className="text-destructive" onClick={() => void removeChecked()}>{t("삭제")}</Button>
              <Button variant="ghost" className="ml-auto" onClick={() => setChecked(new Set())}>{t("선택 해제")}</Button>
            </div>
          ) : (
            <div className="sticky top-0 z-20 flex h-12 items-center gap-2 border-b border-border bg-card px-4">
              <Input className="w-56" value={query} placeholder={t("검색")} aria-label={t("공격 기법")} onChange={(event) => setQuery(event.target.value)} />
              <Select value={phaseFilter} aria-label={t("전술")} className="w-40" onChange={(event) => setPhaseFilter(event.target.value)}><option value="">{t("전술")}: {t("전체")}</option>{PHASES.map((phase) => <option key={phase} value={phase}>{phaseLabel(phase)}</option>)}</Select>
              <Select value={levelFilter} aria-label={t("상태")} className="w-36" onChange={(event) => setLevelFilter(event.target.value as Level)}><option value="">{t("상태")}: {t("전체")}</option><option value="ok">{t("준비됨")}</option><option value="warning">{t("확인 필요")}</option><option value="error">{t("오류")}</option></Select>
            </div>
          ))}
          <table className={cn("w-full min-w-[900px] border-collapse text-left text-sm", readOnly && "table-fixed")}>
            <thead className="bg-card text-xs text-muted-foreground">
              <tr className="h-9 border-b border-border">
                <th className="w-10 pl-4 font-normal">{!readOnly && <input type="checkbox" className="size-4 accent-primary" aria-label={t("모두 선택")} checked={checked.size > 0 && checked.size === view.steps.length} onChange={(event) => setChecked(event.target.checked ? new Set(view.steps.map((step) => step.id)) : new Set())} />}</th>
                <th className="w-6 px-0 font-normal" />
                <th className="w-10 px-2 font-normal">#</th>
                {readOnly ? <><th className="w-32 px-2 font-normal">{t("전술")}</th><th className="w-64 px-2 font-normal">{t("공격 기법")}</th><th className="px-2 font-normal">{t("단계 판정 기준")}</th></> : <><th className="min-w-[14rem] px-2 font-normal">{t("공격 기법")}</th><th className="w-36 px-2 font-normal">{t("전술")}</th><th className="w-36 whitespace-nowrap px-2 font-normal">OWASP · CVSS</th><th className="w-28 px-2 font-normal">{t("공격 대상")}</th><th className="w-24 px-2 font-normal">RoE</th><th className="w-20 px-2 font-normal">{t("절차")}</th><th className="w-20 px-2 font-normal">{t("판정")}</th><th className="w-24 px-2 font-normal">{t("상태")}</th></>}
              </tr>
            </thead>
            <tbody>
              {rows.map(({ step, index, level }) => {
                const verdict = !readOnly && roe ? stepVerdict({ ...step, impact: impactOf(step.tags) }, roe).decision : undefined;
                const evidence = threatOf(step.tags) ?? findingOf(step.tags);
                const risk = techniqueRisk(step.technique_id, vectors);
                return (
                  <tr key={step.id} onDragOver={(event) => { if (dragId) event.preventDefault(); }} onDrop={() => { if (dragId && dragId !== step.id) reorderTo(dragId, index); setDragId(null); }} aria-selected={step.id === selectedStepId} onClick={() => setSelectedStepId(step.id)} onDoubleClick={() => setEditingId(step.id)} className={cn("h-10 cursor-pointer border-b border-border transition-colors hover:bg-accent/50", step.id === selectedStepId && "bg-accent")}>
                    <td className="pl-4" onClick={(event) => event.stopPropagation()}>{!readOnly && <input type="checkbox" className="size-4 accent-primary" aria-label={`${index + 1}`} checked={checked.has(step.id)} onChange={() => toggleChecked(step.id)} />}</td>
                    <td className="px-0 text-muted-foreground" onClick={(event) => event.stopPropagation()}>{!readOnly && <span draggable aria-label={t("끌어서 순서 바꾸기")} title={t("끌어서 순서 바꾸기")} onDragStart={() => setDragId(step.id)} onDragEnd={() => setDragId(null)} className="grid size-6 cursor-grab place-items-center select-none">⋮⋮</span>}</td>
                    <td className="px-2 tabular-nums text-muted-foreground">{index + 1}</td>
                    {readOnly
                      ? <><td className="px-2">{step.phase ? phaseLabel(step.phase) : "—"}</td><td className="max-w-0 px-2"><span className="flex items-baseline gap-2"><span className="shrink-0 font-mono text-xs text-muted-foreground">{step.code}</span><span className="truncate">{step.label}</span></span></td><td title={step.observation} className="max-w-0 truncate px-2 font-mono text-xs text-muted-foreground">{step.observation.replace(/\s+/g, " ")}</td></>
                      : <>
                        <td className={cn("max-w-[22rem] px-2", !step.technique_id && "text-muted-foreground")} title={evidence ?? undefined}><span className="flex items-baseline gap-2"><span className="shrink-0 font-mono text-xs text-muted-foreground">{step.technique_id ? attackOf(step.technique_id) : ""}</span><span className="truncate">{step.technique_id ? techniqueNames[step.technique_id] ?? step.technique_id : t("고르세요")}</span>{evidence && <span className="shrink-0 font-mono text-xs text-muted-foreground">{evidence}</span>}</span></td>
                        <td className="px-2 text-muted-foreground">{phaseLabel(step.phase || "Execution")}</td>
                        <td className="px-2 font-mono text-xs text-muted-foreground" title={risk ? `${risk.cwe} · ${owaspName(risk.owasp)}` : undefined}>{risk ? <>{risk.owasp.slice(0, 3)}{risk.score !== null && risk.band && <> · <span className={cn("tabular-nums", BAND_TEXT[risk.band])}>{risk.score.toFixed(1)}</span></>}</> : "—"}</td>
                        <td className="px-2 text-muted-foreground">{t(roleLabel(roleOf(step.tags)))}</td>
                        <td className="px-2">{verdict ? <span className={verdict === "deny" ? "text-destructive" : verdict === "require_approval" ? "text-warning" : "text-muted-foreground"}>{t(verdict === "deny" ? "금지" : verdict === "require_approval" ? "사전 승인" : "허용")}</span> : <span className="text-muted-foreground">—</span>}</td>
                        <td className={cn("px-2 text-xs", step.description.trim() ? "text-muted-foreground" : "text-foreground")}>{step.description.trim() ? t("작성됨") : t("필요")}</td>
                        <td className={cn("px-2 text-xs", step.observation.trim() ? "text-muted-foreground" : "text-foreground")}>{step.observation.trim() ? t("작성됨") : t("필요")}</td>
                        <td className="px-2">{level === "error" ? <span className="inline-flex items-center gap-1.5 text-destructive">{dot("error")}{t("오류")}</span> : <span className="text-muted-foreground">{level === "warning" ? t("확인 필요") : t("준비됨")}</span>}</td>
                      </>}
                  </tr>
                );
              })}
            </tbody>
          </table>
          {rows.length === 0 && (view.steps.length === 0 && !readOnly
            ? null
            : <p className="m-0 px-4 py-10 text-center text-sm text-muted-foreground">{view.steps.length === 0 ? t("등록된 공격 단계가 없습니다.") : t("조건에 맞는 공격 단계가 없습니다")}</p>)}
        </section>
            </>}
        </div>
        <aside className="flex w-[22rem] shrink-0 flex-col border-l border-border bg-card" aria-label={t("속성")}>
          {readOnly && !selectedStep
            ? <div className="min-h-0 flex-1 overflow-y-auto">{catalogDetail ? <CatalogFacts detail={catalogDetail} runs={catalogRuns} /> : null}</div>
            : <>
              <Fold title={t("속성")} aside={selectedStep ? `${view.steps.findIndex((step) => step.id === selectedStep.id) + 1}` : t("시나리오")} open={folds.properties} onToggle={() => folds.setProperties(!folds.properties)} grow>
                {selectedStep
                  ? <StepProperties step={selectedStep} number={view.steps.findIndex((step) => step.id === selectedStep.id) + 1} name={selectedStep.label ?? techniqueNames[selectedStep.technique_id] ?? (selectedStep.technique_id || t("공격 기법을 고르세요"))} readOnly={readOnly} onChange={(patch) => changeStep(selectedStep.id, patch)} onOpen={() => setEditingId(selectedStep.id)} onDuplicate={() => duplicateStep(selectedStep.id)} onRemove={() => void removeStep(selectedStep.id)} />
                  : <ScenarioPanel document={document} steps={document.steps} onChange={(patch) => change(patch)} />}
              </Fold>
              {!readOnly && <Fold title={t("문제")} aside={problems.length > 0 ? String(problems.length) : undefined} open={folds.problems} onToggle={() => folds.setProblems(!folds.problems)}>
                <div className="max-h-72 overflow-y-auto"><ProblemList problems={problems} names={new Map(view.steps.map((step, index) => [step.id, `${index + 1} · ${step.technique_id ? attackOf(step.technique_id) : "—"}`]))} selectedStepId={selectedStepId} onSelect={setSelectedStepId} onFix={applyFix} /></div>
              </Fold>}
            </>}
        </aside>
      </div>
      {!readOnly && <footer className="flex h-8 shrink-0 items-center gap-4 border-t border-border bg-card px-4 text-xs text-muted-foreground">
        <span className="tabular-nums">{selectedStep ? t("{n}번 공격 단계 선택", { n: view.steps.findIndex((step) => step.id === selectedStep.id) + 1 }) : t("선택 없음")}</span>
        <span>{saved ? t("저장됨") : t("저장하지 않은 변경")}</span>
        <button type="button" onClick={() => { folds.setProblems(true); }} className={cn("flex h-6 items-center gap-1.5 rounded-md border-0 bg-transparent px-2 text-xs shadow-none outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring", errors.length ? "text-destructive" : "text-muted-foreground")}>
          {errors.length ? <>{dot("error")}{t("오류 {n}", { n: errors.length })}</> : problems.length ? t("확인 필요 {n}", { n: problems.length }) : t("검증 통과")}
        </button>
        <span className="ml-auto">
            <Popover align="end" className="w-80 p-0" trigger={({ toggle }) => (
              <button type="button" onClick={toggle} aria-label="RoE" className="flex h-6 items-center rounded-md border-0 bg-transparent px-2 text-xs shadow-none outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring">
                <span className={problems.some((problem) => problem.code === "roe-deny") ? "text-destructive" : ""}>{roe ? `RoE v${roe.version}` : t("RoE 없음")}</span>
              </button>)}>
              {roe ? <div className="text-sm">
                <p className="m-0 border-b border-border px-4 py-3"><span className="block font-medium">{roe.label}</span><span className="text-xs text-muted-foreground">v{roe.version} · {t("승인")}{(roe.valid_until ?? roe.rules?.valid_until) ? ` · ~${(roe.valid_until ?? roe.rules?.valid_until)!.slice(0, 10)}` : ""}</span></p>
                <ul className="m-0 max-h-64 list-none overflow-y-auto p-0">{Array.from(new Set(document.steps.flatMap((step) => stepVerdict({ ...step, impact: impactOf(step.tags) }, roe).actions.map((item) => item.action)))).map((action) => { const decision = decisionOf(roe, action); return <li key={action} className="flex items-center justify-between gap-3 border-b border-border px-4 py-2 last:border-b-0"><span>{t(ACTION_LABEL[action] ?? action)}</span><span className={decision === "deny" ? "text-destructive" : decision === "require_approval" ? "text-warning" : "text-muted-foreground"}>{t(decision === "deny" ? "금지" : decision === "require_approval" ? "사전 승인 필요" : "허용")}</span></li>; })}</ul>
                {document.steps.length === 0 && <p className="m-0 px-4 py-4 text-muted-foreground">{t("공격 단계를 추가하면 필요한 행동의 허용 여부가 보입니다")}</p>}
              </div> : <p className="m-0 px-4 py-4 text-sm text-muted-foreground">{t("이 환경에 승인된 RoE가 없습니다. 교전 규칙 페이지에서 승인하세요.")}</p>}
            </Popover>
        </span>
      </footer>}

      <Dialog open={Boolean(editingStep)} onOpenChange={(open) => { if (!open) setEditingId(null); }}>
        <DialogContent className="flex h-[min(46rem,calc(100dvh-3rem))] w-[calc(100vw-3rem)] max-w-[72rem] flex-col gap-0 overflow-hidden p-0 sm:max-w-[72rem]">
          <DialogTitle className="sr-only">{t("공격 단계")}</DialogTitle>
          {editingStep && (
            <>
              <div className="min-h-0 flex-1">
                <StepPanel columns step={editingStep} number={view.steps.findIndex((step) => step.id === editingStep.id) + 1} previousRole={view.steps.findIndex((step) => step.id === editingStep.id) > 0 ? roleOf(view.steps[view.steps.findIndex((step) => step.id === editingStep.id) - 1]!.tags) : undefined} first={view.steps.findIndex((step) => step.id === editingStep.id) === 0} last={view.steps.findIndex((step) => step.id === editingStep.id) === view.steps.length - 1} techniques={techniques} problems={problemsOf(editingStep.id)} readOnly={readOnly}
        onFix={(fix) => applyFix(editingStep.id, fix)} roeVerdict={readOnly ? undefined : stepVerdict({ ...editingStep, impact: impactOf(editingStep.tags) }, roe)} onChange={(patch) => changeStep(editingStep.id, patch)} onMove={(direction) => moveStep(editingStep.id, direction)} onDuplicate={() => duplicateStep(editingStep.id)} onRemove={() => void removeStep(editingStep.id)} onClose={() => setEditingId(null)} />
              </div>
              <footer className="flex items-center justify-between border-t border-border px-4 py-3">
                <span className="text-xs tabular-nums text-muted-foreground">{view.steps.findIndex((step) => step.id === editingStep.id) + 1} / {view.steps.length}</span>
                <div className="flex items-center gap-2">
                  <Button variant="outline" disabled={view.steps.findIndex((step) => step.id === editingStep.id) <= 0} onClick={() => { const next = view.steps[view.steps.findIndex((step) => step.id === editingStep.id) - 1]?.id ?? null; setSelectedStepId(next); setEditingId(next); }}>{t("이전 단계")}</Button>
                  <Button variant="outline" disabled={view.steps.findIndex((step) => step.id === editingStep.id) >= view.steps.length - 1} onClick={() => { const next = view.steps[view.steps.findIndex((step) => step.id === editingStep.id) + 1]?.id ?? null; setSelectedStepId(next); setEditingId(next); }}>{t("다음 단계")}</Button>
                  <Button onClick={() => setEditingId(null)}>{t("완료")}</Button>
                </div>
              </footer>
            </>
          )}
        </DialogContent>
      </Dialog>
    </main>
  );
}
