import { useBrowserTrace } from "../browser-mirror/useBrowserTrace";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { TriangleAlert } from "@/components/ui/icons";
import { toast } from "sonner";
import { t } from "@/i18n";
import { api, reportCsvUrl, reportExportUrl } from "../../api/client";
import { formatDateTimeWithYear } from "../../utils/format";
import { Button } from "../ui/button";
import { Button as KitButton, Dropdown, Menu } from "@/components/ui/kit";
import { confirm } from "../ui/confirm";
import { Input } from "../ui/input";
import { Popover } from "../ui/popover";
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "../ui/resizable";
import { Skeleton } from "../ui/skeleton";
import { AttackAppendix, NotReached, RulesOfEngagement, WstgCoverage } from "./Appendix";
import { FindingForm } from "./FindingForm";
import { Outline } from "./Outline";
import { Overview, type Selection } from "./Overview";
import { PagedPreview, type PagedHandle } from "./PagedPreview";
import { ReportDocument } from "./ReportDocument";
import { InfoSection, ScopeSection, SummarySection } from "./SectionForms";
import { MethodologyPage, NotesPage } from "./WorkPages";
import { StatusSelect } from "./fields";
import { blankFinding, newId, type AiField, type Catalog, type LibraryItem, type ReportDoc, type ReportFinding } from "./types";
import { useDrafts, type DraftTarget } from "./useDrafts";
import { useReport, type SaveState } from "./useReport";

const SAVE_LABEL: Record<SaveState, string> = { saved: "저장됨", dirty: "변경됨", saving: "저장 중…", error: "저장 실패", conflict: "충돌", locked: "확정됨", review: "검토 필요" };
const APPENDIX_LABEL = { wstg: "OWASP WSTG 커버리지", not_reached: "검토 대상·미도달 항목", roe: "교전 규칙", attack: "ATT&CK · 단계" } as const;
const PANEL_KEY = "tempera-report-preview";

/** The id in the document that a selection scrolls the preview to. */
const anchorOf = (selection: Selection) => (selection.kind === "finding" ? `rd-f-${selection.id}` : selection.kind === "section" ? (selection.id === "executive_summary" ? "rd-summary" : "rd-scope") : selection.kind === "appendix" ? "rd-appendix" : "rd-overview");

/**
 * The report of one Run, edited the way SysReptor edits a project: the sections and findings down the left with a status on each, the open
 * one in the middle, and the finished document beside it or one switch away. Ghostwriter's finding table is the overview. What the Run itself
 * says (RoE result, techniques, steps) sits in the appendices and is only read. A model can draft a field; its draft is a suggestion until applied.
 */
export function ReportEditor({ runId }: { runId: string }) {
  const { payload, doc: liveDoc, loading, error, saveState, snapshot, update, reload, keepVersion, openVersion } = useReport(runId);
  const [panel, setPanel] = useState(() => { try { const stored = localStorage.getItem(PANEL_KEY); if (stored) return stored === "open"; } catch { /* storage unavailable */ } return window.innerWidth >= 1280; });
  const [selection, setSelection] = useState<Selection>({ kind: "overview" });
  const [printing, setPrinting] = useState(false);
  const [versionNote, setVersionNote] = useState("");
  const [catalog, setCatalog] = useState<Catalog>();
  const [library, setLibrary] = useState<LibraryItem[]>([]);
  const previewRef = useRef<PagedHandle>(null);

  useEffect(() => { setSelection({ kind: "overview" }); }, [runId]);
  const togglePanel = () => setPanel((open) => { const next = !open; try { localStorage.setItem(PANEL_KEY, next ? "open" : "closed"); } catch { /* storage unavailable */ } return next; });
  useEffect(() => { api.getReportCatalog().then(setCatalog).catch(() => setCatalog(undefined)); }, []);
  const loadLibrary = useCallback(() => { api.getReportLibrary().then((items: LibraryItem[]) => setLibrary(Array.isArray(items) ? items : [])).catch(() => setLibrary([])); }, []);
  useEffect(() => { loadLibrary(); }, [loadLibrary]);
  useEffect(() => {
    if (!printing) return;
    // The paper is white in either theme; the console's dark class would darken the tokens the document reads.
    const root = document.documentElement;
    const wasDark = root.classList.contains("dark");
    root.classList.remove("dark");
    const done = () => { root.classList.toggle("dark", wasDark); setPrinting(false); };
    window.addEventListener("afterprint", done, { once: true });
    const timer = window.setTimeout(() => window.print(), 50);
    return () => { window.clearTimeout(timer); window.removeEventListener("afterprint", done); root.classList.toggle("dark", wasDark); };
  }, [printing]);
  useEffect(() => {
    if (!panel || selection.kind === "document") return;
    previewRef.current?.scrollTo(anchorOf(selection));
  }, [panel, selection]);

  const view = snapshot ?? payload;
  // The Run's browser recording and the pictures along it, to attach to a finding; empty when the coordinator that holds them is away.
  const { model: trace } = useBrowserTrace(runId, false);
  const signature = useMemo(() => JSON.stringify([snapshot ? snapshot.doc : liveDoc, view?.findings, view?.derived, payload?.versions, snapshot?.version?.version]), [snapshot, liveDoc, view, payload?.versions]);
  const doc = snapshot ? snapshot.doc : liveDoc;
  const findings = useMemo(() => view?.findings ?? [], [view]);
  const readOnly = Boolean(snapshot) || saveState === "conflict" || saveState === "locked" || doc?.status === "finished";

  const change = useCallback((next: (current: ReportDoc) => ReportDoc, now = false) => update(next, now), [update]);
  const patchFinding = useCallback((id: string, patch: Partial<ReportFinding>) => change((current) => ({ ...current, findings: current.findings.map((item) => (item.id === id ? { ...item, ...patch } : item)) })), [change]);

  // A draft the author applied is text a model wrote: it is listed in `ai_drafts` until someone marks it reviewed.
  const writeDraft = useCallback((target: DraftTarget, text: string) => {
    if (target.field === "executive_summary") { change((current) => ({ ...current, executive_summary: text, ai_drafts: ["executive_summary"] })); return; }
    const field = target.field as AiField;
    change((current) => ({ ...current, findings: current.findings.map((item) => (item.id === target.findingId ? { ...item, [field]: text, ai_drafts: item.ai_drafts.includes(field) ? item.ai_drafts : [...item.ai_drafts, field] } : item)) }));
  }, [change]);
  const reviewDraft = useCallback((target: DraftTarget) => {
    if (target.field === "executive_summary") { change((current) => ({ ...current, ai_drafts: [] })); return; }
    change((current) => ({ ...current, findings: current.findings.map((item) => (item.id === target.findingId ? { ...item, ai_drafts: item.ai_drafts.filter((entry) => entry !== target.field) } : item)) }));
  }, [change]);
  const drafts = useDrafts(runId, liveDoc, writeDraft, reviewDraft);

  if (loading && !payload) return <div className="grid gap-3 p-6"><Skeleton className="h-10 w-full" /><Skeleton className="h-64 w-full" /></div>;
  if (!payload || !doc || !view) return <div className="p-6"><p role="alert" className="m-0 text-sm text-destructive">{error || t("리포트를 불러오지 못했습니다.")}</p><Button type="button" variant="outline" size="sm" className="mt-3" onClick={() => void reload()}>{t("다시 시도")}</Button></div>;

  const pendingAi = doc.ai_drafts.length + doc.findings.reduce((sum, item) => sum + item.ai_drafts.length, 0);
  const setStatus = (status: ReportDoc["status"]) => {
    if (status === "finished" && pendingAi) { toast.error(t("AI가 쓴 {n}개 항목을 먼저 검토해야 확정할 수 있습니다.", { n: pendingAi })); return; }
    if (status === "finished" && view.derived.assessment && !["accepted", "rejected"].includes(view.derived.assessment.review_status ?? "")) { toast.error(t("평가의 사람 검토를 완료해야 리포트를 확정할 수 있습니다.")); return; }
    if (status === "finished" && view.derived.unreviewed_confirmed_cwes.length) { toast.error(t("사람 검토가 끝나지 않은 취약점 항목이 포함되어 있습니다: {ids}", { ids: view.derived.unreviewed_confirmed_cwes.join(", ") })); return; }
    change((current) => ({ ...current, status }), true);
  };
  const addFinding = () => { const created = blankFinding(); change((current) => ({ ...current, findings: [...current.findings, created] })); setSelection({ kind: "finding", id: created.id }); };
  const moveFinding = (id: string, direction: -1 | 1) => change((current) => {
    const at = current.findings.findIndex((item) => item.id === id);
    const to = at + direction;
    if (at < 0 || to < 0 || to >= current.findings.length) return current;
    const next = [...current.findings];
    [next[at], next[to]] = [next[to], next[at]];
    return { ...current, findings: next };
  });
  const removeFinding = async (finding: ReportFinding) => {
    if (!(await confirm({ title: t("취약점 항목을 삭제할까요?"), description: finding.title || t("제목 없음"), confirmLabel: t("삭제"), destructive: true }))) return;
    const at = doc.findings.findIndex((item) => item.id === finding.id);
    change((current) => ({ ...current, findings: current.findings.filter((item) => item.id !== finding.id) }));
    setSelection({ kind: "overview" });
    toast(t("취약점 항목을 삭제했습니다."), {
      description: finding.title || t("제목 없음"), duration: 8000,
      action: { label: t("실행 취소"), onClick: () => { change((current) => ({ ...current, findings: [...current.findings.slice(0, at), finding, ...current.findings.slice(at)] })); setSelection({ kind: "finding", id: finding.id }); } },
    });
  };
  /** Dradis's issue merge: what the source finding carries is added to the target, then the source goes. */
  const mergeFinding = (sourceId: string, targetId: string) => {
    const source = doc.findings.find((item) => item.id === sourceId);
    if (!source) return;
    const union = <T,>(first: T[], second: T[], key: (item: T) => string) => [...first, ...second.filter((item) => !first.some((entry) => key(entry) === key(item)))];
    change((current) => ({
      ...current,
      findings: current.findings.filter((item) => item.id !== sourceId).map((item) => (item.id !== targetId ? item : {
        ...item,
        affected_components: union(item.affected_components, source.affected_components, (value) => value),
        references: union(item.references, source.references, (value) => value),
        tags: union(item.tags, source.tags, (value) => value),
        attack: union(item.attack, source.attack, (value) => value.id),
        evidence: [...item.evidence, ...source.evidence.filter((entry) => !item.evidence.some((own) => own.id === entry.id))],
        notes: [...item.notes, ...source.notes],
        ai_drafts: union(item.ai_drafts, source.ai_drafts, (value) => value),
        steps_to_reproduce: item.steps_to_reproduce.trim() ? item.steps_to_reproduce : source.steps_to_reproduce,
      })),
    }));
    setSelection({ kind: "finding", id: targetId });
    toast.success(t("취약점 항목을 병합했습니다."));
  };
  const keepInLibrary = async (finding: ReportFinding) => {
    try { await api.addToLibrary(finding, runId); loadLibrary(); toast.success(t("라이브러리에 저장했습니다.")); } catch (cause) { toast.error(cause instanceof Error ? cause.message : t("라이브러리에 저장하지 못했습니다.")); }
  };
  const addFromLibrary = (item: LibraryItem) => {
    const created: ReportFinding = { ...blankFinding(), ...item.finding, id: newId(), status: "in_progress", notes: [], ai_drafts: [], evidence: [], affected_components: [], steps_to_reproduce: "", proof: { state: "manual", step: null } };
    change((current) => ({ ...current, findings: [...current.findings, created] }));
    setSelection({ kind: "finding", id: created.id });
  };
  const deleteFromLibrary = async (item: LibraryItem) => {
    if (!(await confirm({ title: t("라이브러리에서 삭제할까요?"), description: item.title, confirmLabel: t("삭제"), destructive: true }))) return;
    try { await api.removeFromLibrary(item.library_id); loadLibrary(); } catch { toast.error(t("삭제하지 못했습니다.")); }
  };
  const saveVersion = async () => { await keepVersion(versionNote.trim()); setVersionNote(""); };

  const selectedFinding = selection.kind === "finding" ? doc.findings.find((item) => item.id === selection.id) : undefined;
  const sectionProps = { doc, disabled: readOnly, onChange: change };
  const body = selection.kind === "section" ? (
    selection.id === "executive_summary" ? <SummarySection {...sectionProps} derived={view.derived} ai={drafts.controls({ field: "executive_summary" }, doc.ai_drafts.includes("executive_summary"))} />
      : selection.id === "scope" ? <ScopeSection {...sectionProps} /> : <InfoSection {...sectionProps} versions={payload.versions} />
  ) : selectedFinding ? (
    <FindingForm
      key={selectedFinding.id} runId={runId} trace={trace} figureBase={doc.findings.slice(0, doc.findings.findIndex((item) => item.id === selectedFinding.id)).reduce((sum, item) => sum + item.evidence.filter((entry) => entry.include).length, 0)} finding={selectedFinding} scored={findings.find((item) => item.id === selectedFinding.id)} actions={view.derived.actions} captures={view.derived.captures} catalog={catalog}
      drafts={(field) => drafts.controls({ field, findingId: selectedFinding.id }, selectedFinding.ai_drafts.includes(field))} drafting={drafts.anyBusy} disabled={readOnly}
      first={doc.findings[0]?.id === selectedFinding.id} last={doc.findings[doc.findings.length - 1]?.id === selectedFinding.id}
      onChange={(patch) => patchFinding(selectedFinding.id, patch)} onMove={(direction) => moveFinding(selectedFinding.id, direction)} onDelete={() => void removeFinding(selectedFinding)} onDraftEmpty={() => void drafts.requestEmpty(selectedFinding.id)}
      onEditField={(field, instruction, currentText) => void drafts.editField({ field, findingId: selectedFinding.id }, instruction, currentText)}
      mergeTargets={doc.findings.filter((item) => item.id !== selectedFinding.id)} onMerge={(targetId) => mergeFinding(selectedFinding.id, targetId)} onKeep={() => void keepInLibrary(selectedFinding)}
    />
  ) : selection.kind === "work" ? (
    selection.id === "methodology" ? <MethodologyPage {...sectionProps} seed={view.derived.methodology_seed} /> : <NotesPage {...sectionProps} />
  ) : selection.kind === "appendix" ? (
    <div className="flex flex-col gap-3">
      <h2 className="m-0 text-base font-semibold">{t(APPENDIX_LABEL[selection.id])}</h2>
      {selection.id === "wstg" ? <WstgCoverage findings={findings} /> : selection.id === "not_reached" ? <NotReached derived={view.derived} /> : selection.id === "roe" ? <RulesOfEngagement derived={view.derived} /> : <AttackAppendix derived={view.derived} />}
    </div>
  ) : <Overview doc={doc} findings={findings} derived={view.derived} onOpen={setSelection} />;

  const document_ = <ReportDocument runId={runId} doc={doc} findings={findings} derived={view.derived} version={snapshot?.version ?? null} versions={payload.versions} />;
  return (
    <div className="mx-auto flex min-h-0 w-full max-w-[1440px] flex-1 flex-col px-4 md:px-6">
      <div className="flex flex-wrap items-center gap-2 border-b border-border py-2">
        <StatusSelect label={t("리포트 상태")} value={doc.status} disabled={Boolean(snapshot) || saveState === "conflict"} onChange={setStatus} />
        <span className="text-sm opacity-70" role="status">{t(SAVE_LABEL[saveState])}{!payload.persisted && saveState === "saved" ? ` · ${t("초안")}` : ""}</span>
        <div className="ml-auto flex items-center gap-2">
          <KitButton appearance={panel ? "primary" : "secondary"} disabled={selection.kind === "document"} label={t("미리보기")} onClick={togglePanel} />
          <Popover trigger={({ open, toggle }) => <KitButton appearance="secondary" isMenu aria-expanded={open} label={snapshot ? `v${snapshot.version?.version}` : t("버전")} onClick={toggle} />} className="w-80">
            {(close) => (
              <div className="flex flex-col gap-1">
                <button type="button" onClick={() => { close(); void openVersion(null); }} className="flex h-8 items-center rounded-md border-0 bg-transparent px-2 text-left text-sm shadow-none hover:bg-accent">{t("현재 문서")}</button>
                {payload.versions.map((item) => (
                  <button type="button" key={item.version} onClick={() => { close(); void openVersion(item.version); }} className="flex flex-col items-start rounded-md border-0 bg-transparent px-2 py-1 text-left shadow-none hover:bg-accent">
                    <span className="text-sm">v{item.version}{item.description ? ` · ${item.description}` : ""}</span>
                    <small className="text-xs text-muted-foreground">{formatDateTimeWithYear(item.created_at)} · {item.created_by}</small>
                  </button>
                ))}
                <div className="mt-1 flex items-center gap-1.5 border-t border-border pt-2">
                  <Input value={versionNote} placeholder={t("버전 설명")} aria-label={t("버전 설명")} disabled={Boolean(snapshot)} onChange={(event) => setVersionNote(event.target.value)} />
                  <Button type="button" size="sm" disabled={Boolean(snapshot) || saveState === "conflict"} onClick={() => { close(); void saveVersion(); }}>{t("버전 저장")}</Button>
                </div>
              </div>
            )}
          </Popover>
          <Dropdown toggle={<KitButton appearance="secondary" isMenu label={t("내보내기")} />}>
            <Menu>
              <Menu.Item onClick={() => setPrinting(true)}>{t("PDF · 인쇄해서 저장")}</Menu.Item>
              <Menu.Item onClick={() => { window.location.href = reportCsvUrl(runId); }}>{t("CSV · 취약점 항목 목록")}</Menu.Item>
              <Menu.Item onClick={() => { window.location.href = reportExportUrl(runId, snapshot?.version?.version); }}>{t("JSON · 문서 전체")}</Menu.Item>
            </Menu>
          </Dropdown>
        </div>
      </div>

      {saveState === "conflict" && <p role="alert" className="m-0 flex items-center gap-2 border-b border-destructive/40 bg-destructive/10 px-4 py-2 text-sm text-destructive"><TriangleAlert className="size-4" />{t("다른 곳에서 먼저 저장했습니다. 저장되지 않은 변경은 반영되지 않았습니다.")}<Button type="button" size="sm" variant="outline" onClick={() => void reload()}>{t("다시 불러오기")}</Button></p>}
      {saveState === "locked" && <p role="alert" className="m-0 border-b border-border bg-secondary px-4 py-2 text-sm">{t("확정된 리포트는 수정할 수 없습니다. 상태를 바꾸면 다시 편집할 수 있습니다.")}</p>}
      {saveState === "error" && <p role="alert" className="m-0 border-b border-destructive/40 bg-destructive/10 px-4 py-2 text-sm text-destructive">{t("저장하지 못했습니다. 연결을 확인하세요.")}</p>}
      {saveState === "review" && <p role="alert" className="m-0 border-b border-warning/40 bg-warning/10 px-4 py-2 text-sm">{t("평가와 취약점 항목의 사람 검토를 완료한 뒤 다시 저장하세요.")}</p>}
      {snapshot && <p className="m-0 flex items-center gap-2 border-b border-border bg-secondary px-4 py-2 text-sm">v{snapshot.version?.version} · {formatDateTimeWithYear(snapshot.version?.created_at)} · {snapshot.version?.created_by}<Button type="button" size="sm" variant="outline" onClick={() => void openVersion(null)}>{t("현재 문서로")}</Button></p>}

      <div className="flex min-h-0 flex-1">
        <Outline doc={doc} findings={findings} derived={view.derived} library={library} selection={selection} onSelect={setSelection} onAdd={addFinding} onAddFromLibrary={addFromLibrary} onDeleteLibrary={(item) => void deleteFromLibrary(item)} onMove={moveFinding} onDelete={(id) => { const found = doc.findings.find((item) => item.id === id); if (found) void removeFinding(found); }} disabled={readOnly} />
        {selection.kind === "document" ? (
          <div className="relative min-h-0 min-w-0 flex-1"><div className="absolute inset-0"><PagedPreview signature={signature}>{document_}</PagedPreview></div></div>
        ) : panel ? (
          <div className="relative min-h-0 min-w-0 flex-1"><ResizablePanelGroup orientation="horizontal" className="absolute inset-0">
            <ResizablePanel defaultSize="50%" minSize="30%" className="relative min-h-0"><div className="absolute inset-0 overflow-y-auto px-5 py-5"><div className="mx-auto max-w-3xl">{body}</div></div></ResizablePanel>
            <ResizableHandle />
            <ResizablePanel defaultSize="50%" minSize="30%" className="relative min-h-0">
              <div className="absolute inset-0"><PagedPreview ref={previewRef} signature={signature}>{document_}</PagedPreview></div>
            </ResizablePanel>
          </ResizablePanelGroup></div>
        ) : (
          <div className="min-h-0 min-w-0 flex-1 overflow-y-auto px-6 py-5"><div className="mx-auto max-w-5xl">{body}</div></div>
        )}
      </div>
      {printing && createPortal(<div className="report-print-root">{document_}</div>, document.body)}
    </div>
  );
}
