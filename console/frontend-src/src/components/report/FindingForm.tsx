import { useState } from "react";
import { ArrowDown, ArrowUp, BookmarkPlus, ExternalLink, GitMerge, Play, Plus, SendHorizonal, Sparkles, Trash2, X } from "@/components/ui/icons";
import { t } from "@/i18n";
import { reportCaptureUrl } from "../../api/client";
import { Badge } from "../ui/badge";
import { VERDICT_SHAPE } from "../run-analysis/AttackTimeline";
import { cn } from "@/lib/utils";
import { Button } from "../ui/button";
import { Field } from "../ui/field";
import { Input, Select, Textarea } from "../ui/input";
import { Button as KitButton, Dropdown, Menu, TabBar } from "@/components/ui/kit";
import { CvssEditor } from "./CvssEditor";
import { opLabel, subtitleOf } from "../browser-mirror/labels";
import type { TraceModel } from "../browser-mirror/traceModel";
import { FormSection, ListField, MarkdownField, StatusSelect, TextField } from "./fields";
import type { DraftControls } from "./useDrafts";
import { newId, RETEST_LABEL, RETEST_STATUSES, type AiField, type Capture, type Catalog, type DerivedAction, type Evidence, type Note, type ReportFinding, type RetestStatus, type ScoredFinding } from "./types";

const actionLine = (action: DerivedAction) => `#${action.seq + 1} ${[action.method, action.path].filter(Boolean).join(" ") || action.technique_id || ""}${action.status_code ? ` → ${action.status_code}` : ""}`;

/** The pictures in the order a writer wants them: the one at the step the Run proved first, then those where the goal fired, then the rest. */
const shelfOrder = (captures: Capture[], proofSeq: number | null | undefined) => {
  const rank = (shot: Capture) => (proofSeq != null && shot.seq === proofSeq ? 0 : shot.canary ? 1 : 2);
  return [...captures].sort((a, b) => rank(a) - rank(b));
};

/** A small picture for an evidence row: the screenshot, the picture of the moment of a recording, or the call of a step. */
function Thumb({ runId, item, action }: { runId: string; item: Evidence; action?: DerivedAction }) {
  const frame = "grid h-12 w-16 shrink-0 place-items-center overflow-hidden rounded border border-border bg-muted";
  if (item.capture) return <span className={cn(frame, "relative")}><img src={reportCaptureUrl(runId, item.capture)} alt="" loading="lazy" className="size-full object-cover object-left-top" />{item.kind === "video" && <Play className="absolute size-4 rounded-full bg-background/80 p-0.5" aria-hidden />}</span>;
  return <span className={cn(frame, "font-mono text-xs text-muted-foreground")}>{item.kind === "video" ? <Play className="size-4" aria-hidden /> : action ? `#${action.seq + 1}` : "—"}</span>;
}

/** What is attached to a finding, and the shelf to attach from: the Run's pictures as thumbnails to pick by looking, its recording by the moment, its steps by the call. */
function EvidenceEditor({ runId, value, actions, captures, trace, proofSeq, figureBase, disabled, onChange }: { runId: string; value: Evidence[]; actions: DerivedAction[]; captures: Capture[]; trace?: TraceModel; proofSeq?: number | null; figureBase: number; disabled?: boolean; onChange: (value: Evidence[]) => void }) {
  const [pick, setPick] = useState("");
  const [moment, setMoment] = useState("");
  const byId = new Map(actions.map((action) => [action.action_id, action]));
  const set = (id: string, patch: Partial<Evidence>) => onChange(value.map((item) => (item.id === id ? { ...item, ...patch } : item)));
  const shelf = shelfOrder(captures, proofSeq);
  const taken = (path: string) => value.find((item) => item.capture === path && item.kind === "capture");
  const toggleShot = (shot: Capture) => {
    const have = taken(shot.path);
    if (have) { onChange(value.filter((item) => item.id !== have.id)); return; }
    onChange([...value, { id: newId(), kind: "capture", capture: shot.path, seq: shot.seq ?? null, name: `${t("캡처")} ${value.filter((item) => item.kind === "capture").length + 1}`, caption: shot.caption, include: true }]);
  };
  const addAction = () => {
    const action = actions.find((item) => item.action_id === pick);
    if (!action) return;
    onChange([...value, { id: newId(), kind: "action", action_id: action.action_id, seq: action.seq, name: `${t("증거")} ${value.length + 1}`, caption: "", include: true }]);
    setPick("");
  };
  const addMoment = () => {
    const at = trace?.actions.find((item) => String(item.index) === moment);
    if (!at || !trace?.video) return;
    onChange([...value, { id: newId(), kind: "video", video: trace.video, at: at.start, capture: at.capture ? `album/${at.capture}` : null, seq: at.seq, name: `${t("영상")} ${value.filter((item) => item.kind === "video").length + 1}`, caption: "", include: true }]);
    setMoment("");
  };
  let figure = figureBase;
  return (
    <div className="flex min-w-0 flex-col gap-3">
      <div className="flex flex-col gap-0.5"><span className="text-sm font-medium">{t("증거")}</span><span className="text-xs text-muted-foreground">{t("사진을 눌러 붙이거나 뗍니다. 번호는 문서의 그림 번호와 같습니다.")}</span></div>
      <div className="flex min-w-0 flex-col gap-3">
        {value.length > 0 && (
          <ul className="m-0 flex list-none flex-col divide-y divide-border rounded-lg border border-border p-0">
            {value.map((item) => {
              const action = item.action_id ? byId.get(item.action_id) : undefined;
              if (item.include) figure += 1;
              return (
                <li key={item.id} className={cn("flex min-w-0 items-center gap-3 p-2.5", !item.include && "opacity-60")}>
                  <Thumb runId={runId} item={item} action={action} />
                  <div className="flex min-w-0 flex-1 flex-col gap-1.5">
                    <div className="flex items-center gap-2">
                      <span className="w-14 shrink-0 text-xs tabular-nums text-muted-foreground">{item.include ? `${t("그림")} ${figure}` : t("제외")}</span>
                      <Input value={item.name} disabled={disabled} placeholder={t("이름")} aria-label={t("증거 이름")} className="h-8 min-w-0 flex-1 text-sm" onChange={(event) => set(item.id, { name: event.target.value })} />
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="w-14 shrink-0" />
                      <Input value={item.caption} disabled={disabled} placeholder={t("설명")} aria-label={t("증거 설명")} className="h-8 min-w-0 flex-1 text-xs" onChange={(event) => set(item.id, { caption: event.target.value })} />
                    </div>
                    {(item.kind === "action" || item.kind === "video") && <p className="m-0 truncate pl-16 font-mono text-xs text-muted-foreground">{item.kind === "video" ? `${item.video ?? ""} · ${Math.floor((item.at ?? 0) / 60)}:${String(Math.floor((item.at ?? 0) % 60)).padStart(2, "0")}` : action ? actionLine(action) : item.seq != null ? `#${item.seq + 1}` : ""}</p>}
                  </div>
                  <label className="flex shrink-0 items-center gap-1.5 text-xs"><input type="checkbox" className="size-4 accent-[var(--primary)]" checked={item.include} disabled={disabled} onChange={(event) => set(item.id, { include: event.target.checked })} />{t("포함")}</label>
                  <Button type="button" variant="ghost" size="icon" disabled={disabled} aria-label={t("삭제")} onClick={() => onChange(value.filter((entry) => entry.id !== item.id))}><X /></Button>
                </li>
              );
            })}
          </ul>
        )}
        {shelf.length > 0 && (
          <div className="flex flex-col gap-1.5">
            <span className="text-xs font-medium text-muted-foreground">{t("Run의 사진")} <span className="tabular-nums">{shelf.length}</span></span>
            <div className="grid max-h-56 grid-cols-[repeat(auto-fill,minmax(112px,1fr))] gap-2 overflow-y-auto">
              {shelf.map((shot) => {
                const on = Boolean(taken(shot.path));
                return (
                  <button key={shot.path} type="button" disabled={disabled} aria-pressed={on} onClick={() => toggleShot(shot)} title={shot.caption || shot.path}
                    className={cn("group relative overflow-hidden rounded-md border bg-muted p-0 text-left shadow-none transition-colors", on ? "border-primary ring-1 ring-primary" : "border-border hover:border-foreground/40")}>
                    <img src={reportCaptureUrl(runId, shot.path)} alt={shot.caption} loading="lazy" className="block aspect-video w-full object-cover object-left-top" />
                    <span className="absolute inset-x-0 bottom-0 flex items-center gap-1 bg-background/85 px-1.5 py-0.5 text-xs tabular-nums">
                      {proofSeq != null && shot.seq === proofSeq && <i className={cn("block shrink-0", VERDICT_SHAPE.goal, "!size-2")} aria-hidden />}
                      <span className="truncate">{shot.seq != null ? `#${shot.seq + 1}` : ""}{on ? ` · ${t("첨부됨")}` : ""}</span>
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        )}
        <div className="flex flex-col gap-2">
          {trace?.video && trace.actions.length > 0 && (
            <div className="flex items-center gap-2">
              <Select className="min-w-0 flex-1" aria-label={t("첨부할 영상 시점")} value={moment} disabled={disabled} onChange={(event) => setMoment(event.target.value)}>
                <option value="">{t("영상에서 시점 선택")}</option>
                {trace.actions.map((item) => <option key={item.index} value={String(item.index)}>{`${Math.floor(item.start / 60)}:${String(Math.floor(item.start % 60)).padStart(2, "0")} · ${opLabel(item.op)} ${subtitleOf(item)}`.trim()}</option>)}
              </Select>
              <Button type="button" variant="outline" size="sm" disabled={disabled || !moment} onClick={addMoment}><Plus />{t("첨부")}</Button>
            </div>
          )}
          <div className="flex items-center gap-2">
            <Select className="min-w-0 flex-1" aria-label={t("첨부할 단계")} value={pick} disabled={disabled} onChange={(event) => setPick(event.target.value)}>
              <option value="">{t("요청 단계 첨부")}</option>
              {actions.filter((action) => action.action_id && !value.some((item) => item.action_id === action.action_id)).map((action) => <option key={action.action_id} value={action.action_id as string}>{actionLine(action)}</option>)}
            </Select>
            <Button type="button" variant="outline" size="sm" disabled={disabled || !pick} onClick={addAction}><Plus />{t("첨부")}</Button>
          </div>
        </div>
      </div>
    </div>
  );
}

/** What the Run itself proved for this finding, set at the top of the PoC: the call, and a button to put it into the text and attach it. */
function RunProof({ finding, actions, disabled, onChange }: { finding: ReportFinding; actions: DerivedAction[]; disabled?: boolean; onChange: (patch: Partial<ReportFinding>) => void }) {
  const proof = finding.proof;
  if (proof.state !== "confirmed" || proof.step == null) return null;
  const action = actions.find((item) => item.seq === proof.step);
  const line = action ? actionLine(action) : `#${proof.step + 1}`;
  const attached = Boolean(action?.action_id && finding.evidence.some((item) => item.action_id === action.action_id));
  const inText = finding.description.includes(line);
  const put = () => {
    const patch: Partial<ReportFinding> = {};
    if (!inText) patch.description = `${finding.description.trim() ? `${finding.description.trim()}\n\n` : ""}${line}`;
    if (action?.action_id && !attached) patch.evidence = [...finding.evidence, { id: newId(), kind: "action", action_id: action.action_id, seq: action.seq, name: `${t("증거")} ${finding.evidence.length + 1}`, caption: "", include: true }];
    onChange(patch);
  };
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg border border-border bg-card px-3 py-2.5">
      <span className="grid size-4 shrink-0 place-items-center" aria-hidden><i className={cn("block", VERDICT_SHAPE.goal)} /></span>
      <span className="text-sm font-medium">{t("Agent 보고 수락됨")}</span>
      <code className="min-w-0 flex-1 truncate font-mono text-xs text-muted-foreground" title={line}>{line}</code>
      <Button type="button" variant="outline" size="sm" disabled={disabled || (inText && attached)} onClick={put}>{inText && attached ? t("PoC에 들어 있음") : t("PoC에 넣기")}</Button>
    </div>
  );
}

export function Notes({ value, disabled, onChange }: { value: Note[]; disabled?: boolean; onChange: (value: Note[]) => void }) {
  const [draft, setDraft] = useState("");
  return (
    <FormSection title={t("내부 메모")}>
      <p className="m-0 text-xs text-muted-foreground">{t("리포트와 내보내기에는 들어가지 않습니다.")}</p>
      {value.map((note) => (
        <div key={note.id} className="flex items-start gap-2 rounded-md bg-background p-2.5">
          <div className="min-w-0 flex-1">
            <div className="text-xs text-muted-foreground">{note.author || t("나")} · {note.at ? new Date(note.at).toLocaleString() : t("방금")}</div>
            <div className="whitespace-pre-wrap break-words text-sm">{note.text}</div>
          </div>
          <Button type="button" variant="ghost" size="icon" disabled={disabled} aria-label={t("삭제")} onClick={() => onChange(value.filter((item) => item.id !== note.id))}><X /></Button>
        </div>
      ))}
      <div className="flex items-start gap-2">
        <Textarea rows={2} value={draft} disabled={disabled} aria-label={t("메모 추가")} placeholder={t("메모 추가")} onChange={(event) => setDraft(event.target.value)} />
        <Button type="button" variant="outline" size="sm" disabled={disabled || !draft.trim()} onClick={() => { onChange([...value, { id: newId(), at: "", author: "", text: draft.trim() }]); setDraft(""); }}>{t("추가")}</Button>
      </div>
    </FormSection>
  );
}

/** One finding with the fields of SysReptor's finding and Ghostwriter's report finding. */
/** Dradis tags: `#group` to group findings, `@name` to say whose they are. Enter adds one. */
function TagsField({ value, disabled, onChange }: { value: string[]; disabled?: boolean; onChange: (value: string[]) => void }) {
  const [draft, setDraft] = useState("");
  const add = () => { const tag = draft.trim(); if (tag && !value.includes(tag)) onChange([...value, tag]); setDraft(""); };
  return (
    <Field label={t("태그")} as="div" hint={t("#분류, @담당처럼 씁니다. Enter로 추가합니다.")}>
      <div className="flex flex-wrap items-center gap-1.5">
        {value.map((tag) => <Badge key={tag} tone="neutral" className="gap-1 pr-0.5">{tag}<button type="button" disabled={disabled} aria-label={`${tag} ${t("삭제")}`} onClick={() => onChange(value.filter((item) => item !== tag))} className="grid size-4 place-items-center rounded border-0 bg-transparent p-0 shadow-none hover:bg-accent"><X /></button></Badge>)}
        <Input value={draft} disabled={disabled} placeholder="#web" aria-label={t("태그 추가")} className="h-7 w-32 text-xs" onChange={(event) => setDraft(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter") { event.preventDefault(); add(); } }} onBlur={add} />
      </div>
    </Field>
  );
}

/** AI 프롬프트 편집 박스 — 자연어 지시로 특정 필드를 편집 요청한다. */
function AiEditBox({ field, currentText, disabled, onEdit }: {
  field: AiField; currentText: string; disabled?: boolean;
  onEdit: (field: AiField, instruction: string, currentText: string) => void;
}) {
  const [instruction, setInstruction] = useState("");
  const [open, setOpen] = useState(false);
  const submit = () => {
    if (!instruction.trim()) return;
    onEdit(field, instruction.trim(), currentText);
    setInstruction("");
    setOpen(false);
  };
  if (!open) return <Button type="button" variant="ghost" size="sm" className="-mt-1 h-6 self-start px-2 text-xs text-muted-foreground" disabled={disabled} onClick={() => setOpen(true)}><Sparkles />{t("AI에게 고치게 하기")}</Button>;
  return (
    <div className="flex items-center gap-1.5">
      <input
        type="text" value={instruction} disabled={disabled} autoFocus
        placeholder={t("어떻게 고칠까요")}
        aria-label={t("AI 편집 지시")}
        className="h-7 min-w-0 flex-1 rounded-md border border-border bg-background px-2 text-xs placeholder:text-muted-foreground/60 focus:outline-none focus:ring-1 focus:ring-ring disabled:opacity-50"
        onChange={(e) => setInstruction(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); submit(); } if (e.key === "Escape") setOpen(false); }}
      />
      <Button type="button" variant="ghost" size="icon" className="size-7" disabled={disabled || !instruction.trim()} aria-label={t("편집 요청")} onClick={submit}>
        <SendHorizonal className="size-3.5" />
      </Button>
    </div>
  );
}

/** One finding with the fields of SysReptor's finding and Ghostwriter's report finding. */
export function FindingForm({ runId, trace, figureBase, finding, scored, actions, captures, catalog, drafts, drafting, disabled, first, last, mergeTargets, onChange, onMove, onDelete, onDraftEmpty, onEditField, onMerge, onKeep }: {
  runId: string; trace?: TraceModel; figureBase: number; finding: ReportFinding; scored: ScoredFinding | undefined; actions: DerivedAction[]; captures: Capture[]; catalog?: Catalog; drafts: (field: AiField) => DraftControls; drafting: boolean;
  disabled?: boolean; first: boolean; last: boolean; mergeTargets: ReportFinding[];
  onChange: (patch: Partial<ReportFinding>) => void; onMove: (direction: -1 | 1) => void; onDelete: () => void; onDraftEmpty: () => void;
  onEditField: (field: AiField, instruction: string, currentText: string) => void;
  onMerge: (targetId: string) => void; onKeep: () => void;
}) {
  const proof = finding.proof;
  const hasEmpty = (["summary", "description", "impact", "recommendation"] as const).some((field) => !finding[field].trim());
  const fillFrom = (id: string) => {
    const item = catalog?.cwe.find((entry) => entry.id === id);
    if (!item) return;
    const bullets = (item.mitigation ?? []).map((line) => `- ${line}`).join("\n");
    onChange({
      cwe: { id: item.id, name: item.name, url: item.url }, owasp: item.owasp ? { id: item.owasp.id, name: item.owasp.name } : finding.owasp,
      cvss_vector: finding.cvss_vector || item.cvss || "", title: finding.title || item.name,
      recommendation: finding.recommendation.trim() ? finding.recommendation : bullets, short_recommendation: finding.short_recommendation || item.mitigation?.[0] || "",
      references: finding.references.includes(item.url) ? finding.references : [...finding.references, item.url],
    });
  };
  const addAttack = (id: string) => {
    const item = catalog?.attack.find((entry) => entry.id === id);
    if (item && !finding.attack.some((entry) => entry.id === id)) onChange({ attack: [...finding.attack, { id: item.id, name: item.name, tactic_id: item.tactic_id, url: item.url }] });
  };
  const [tab, setTab] = useState<"overview" | "repro" | "impact" | "more">("repro");
  const [editTaxa, setEditTaxa] = useState(false);
  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center gap-2">
        <Input value={finding.title} disabled={disabled} placeholder={t("제목")} aria-label={t("제목")} className="h-10 min-w-0 flex-1 text-base font-semibold" onChange={(event) => onChange({ title: event.target.value })} />
        <Dropdown toggle={<KitButton appearance="secondary" isMenu label={t("작업")} />}>
          <Menu style={{ minWidth: 220 }}>
            <Menu.Item onClick={onKeep}>{t("라이브러리에 저장")}</Menu.Item>
            {mergeTargets.length > 0 && (
              <>
                <Menu.Divider />
                <Menu.Heading>{t("합치기 · 이 항목은 삭제됩니다")}</Menu.Heading>
                {mergeTargets.map((target) => <Menu.Item key={target.id} disabled={disabled} onClick={() => onMerge(target.id)}>{target.title || t("제목 없음")}</Menu.Item>)}
              </>
            )}
            <Menu.Divider />
            <Menu.Item disabled={disabled || first} onClick={() => onMove(-1)}>{t("위로")}</Menu.Item>
            <Menu.Item disabled={disabled || last} onClick={() => onMove(1)}>{t("아래로")}</Menu.Item>
            <Menu.Divider />
            <Menu.Item disabled={disabled} onClick={onDelete}>{t("취약점 항목 삭제")}</Menu.Item>
          </Menu>
        </Dropdown>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <StatusSelect value={finding.status} disabled={disabled} onChange={(status) => onChange({ status })} />
        <Input value={finding.assigned_to} disabled={disabled} placeholder={t("담당자")} aria-label={t("담당자")} className="w-36" onChange={(event) => onChange({ assigned_to: event.target.value })} />
        <KitButton appearance="secondary" disabled={disabled || drafting || !hasEmpty} label={drafting ? t("초안 작성 중…") : t("빈 항목 AI 초안")} onClick={onDraftEmpty} />
      </div>

      <TabBar activeTabId={tab} onChange={(_event: unknown, change: { selectedTabId?: string }) => setTab(String(change.selectedTabId) as typeof tab)}>
        <TabBar.Tab tabId="repro" label={t("PoC·재현")} />
        <TabBar.Tab tabId="overview" label={t("개요")} />
        <TabBar.Tab tabId="impact" label={t("영향·대응")} />
        <TabBar.Tab tabId="more" label={t("기타")} />
      </TabBar>

      {tab === "overview" && (
        <>
      <FormSection>
        <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
          <span>{t("Run 판정")}</span>
          <span className="inline-flex items-center gap-1.5 text-foreground">
            <span className="grid size-4 place-items-center" aria-hidden>{proof.state === "confirmed" ? <i className={cn("block", VERDICT_SHAPE.goal)} /> : <i className="block size-2 rounded-full border border-muted-foreground/60" />}</span>
            {proof.state === "confirmed" ? `${t("Agent 보고 수락됨")}${proof.step != null ? ` · #${proof.step + 1}` : ""}` : t("직접 추가")}
          </span>
        </div>
        <CvssEditor vector={finding.cvss_vector} score={scored?.cvss_score ?? null} severity={scored?.severity ?? "info"} disabled={disabled} onChange={(cvss_vector) => onChange({ cvss_vector })} />
        <MarkdownField label="CVSS 산정 근거" value={finding.cvss_rationale ?? ""} disabled={disabled} rows={3} onChange={(cvss_rationale) => onChange({ cvss_rationale })} />
        {Boolean(finding.evidence_refs?.length) && <p className="m-0 text-xs text-muted-foreground">증거 참조: {finding.evidence_refs?.join(", ")}</p>}
        {catalog && (
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label={t("CWE 카탈로그에서 채우기")} hint={t("이름, OWASP, CVSS, 권고와 참고 자료를 비어 있는 곳에만 채웁니다.")}>
              <Select aria-label={t("CWE 카탈로그에서 채우기")} value="" disabled={disabled} onChange={(event) => fillFrom(event.target.value)}>
                <option value="">{t("CWE 선택")}</option>
                {catalog.cwe.map((item) => <option key={item.id} value={item.id}>{item.id} · {item.name}</option>)}
              </Select>
            </Field>
            <Field label={t("ATT&CK 기법 추가")}>
              <Select aria-label={t("ATT&CK 기법 추가")} value="" disabled={disabled} onChange={(event) => addAttack(event.target.value)}>
                <option value="">{t("기법 선택")}</option>
                {catalog.attack.filter((item) => !finding.attack.some((entry) => entry.id === item.id)).map((item) => <option key={item.id} value={item.id}>{item.id} · {item.name}</option>)}
              </Select>
            </Field>
          </div>
        )}
        <TagsField value={finding.tags} disabled={disabled} onChange={(tags) => onChange({ tags })} />
        {editTaxa ? (
        <div className="grid gap-3 sm:grid-cols-2">
          <TextField label="CWE" value={finding.cwe?.id ?? ""} disabled={disabled} placeholder="CWE-79" mono onChange={(id) => onChange({ cwe: id ? { ...finding.cwe, id, url: id.startsWith("CWE-") ? `https://cwe.mitre.org/data/definitions/${id.slice(4)}.html` : finding.cwe?.url } : null })} />
          <TextField label={t("CWE 이름")} value={finding.cwe?.name ?? ""} disabled={disabled || !finding.cwe} onChange={(name) => finding.cwe && onChange({ cwe: { ...finding.cwe, name } })} />
          <TextField label="OWASP Top 10" value={finding.owasp?.id ?? ""} disabled={disabled} placeholder="A03:2021" mono onChange={(id) => onChange({ owasp: id ? { ...finding.owasp, id } : null })} />
          <TextField label={t("OWASP 이름")} value={finding.owasp?.name ?? ""} disabled={disabled || !finding.owasp} onChange={(name) => finding.owasp && onChange({ owasp: { ...finding.owasp, name } })} />
        </div>
        ) : (
          <div className="flex flex-wrap items-center gap-x-6 gap-y-1 text-sm">
            <span><span className="text-muted-foreground">CWE </span><span className="font-mono">{finding.cwe?.id ?? "—"}</span>{finding.cwe?.name && <span className="ml-2">{finding.cwe.name}</span>}</span>
            <span><span className="text-muted-foreground">OWASP </span><span className="font-mono">{finding.owasp?.id ?? "—"}</span>{finding.owasp?.name && <span className="ml-2">{finding.owasp.name}</span>}</span>
            <Button type="button" variant="ghost" size="sm" className="ml-auto h-7 px-2 text-xs" disabled={disabled} onClick={() => setEditTaxa(true)}>{t("수정")}</Button>
          </div>
        )}
        {finding.attack.length > 0 && (
          <Field label="ATT&CK" as="div">
            <div className="flex flex-wrap gap-1.5">
              {finding.attack.map((technique) => (
                <span key={technique.id} className="inline-flex items-center gap-0.5">
                  <a href={technique.url ?? undefined} target="_blank" rel="noreferrer" className="no-underline">
                    <Badge tone="neutral"><span className="font-mono">{technique.id}</span>{technique.name && <span>{technique.name}</span>}<ExternalLink /></Badge>
                  </a>
                  <button type="button" disabled={disabled} aria-label={`${technique.id} ${t("삭제")}`} onClick={() => onChange({ attack: finding.attack.filter((entry) => entry.id !== technique.id) })} className="grid size-5 place-items-center rounded border-0 bg-transparent p-0 text-muted-foreground shadow-none hover:bg-accent [&_svg]:size-3"><X /></button>
                </span>
              ))}
            </div>
          </Field>
        )}
      </FormSection>
<FormSection title={t("취약점 개요")}>
        <MarkdownField label={t("취약점 개요")} required value={finding.summary} disabled={disabled} rows={4} ai={drafts("summary")} onChange={(summary) => onChange({ summary })} />
        <AiEditBox field="summary" currentText={finding.summary} disabled={disabled || drafting} onEdit={onEditField} />
        <ListField label={t("영향받는 구성요소")} required value={finding.affected_components} disabled={disabled} placeholder="https://target/path" onChange={(affected_components) => onChange({ affected_components })} />
      </FormSection>
        </>
      )}
      {tab === "repro" && (
        <>
<RunProof finding={finding} actions={actions} disabled={disabled} onChange={onChange} />
<FormSection>
        <MarkdownField label="PoC" required value={finding.description} disabled={disabled} rows={8} ai={drafts("description")} onChange={(description) => onChange({ description })} />
        <AiEditBox field="description" currentText={finding.description} disabled={disabled || drafting} onEdit={onEditField} />
        <EvidenceEditor runId={runId} value={finding.evidence} actions={actions} captures={captures} trace={trace} proofSeq={proof.step} figureBase={figureBase} disabled={disabled} onChange={(evidence) => onChange({ evidence })} />
      </FormSection>
<FormSection title={t("취약점 발견 과정")}>
        <MarkdownField label={t("발견 과정")} value={finding.discovery_process} disabled={disabled} rows={6} ai={drafts("discovery_process")} onChange={(discovery_process) => onChange({ discovery_process })} />
        <AiEditBox field="discovery_process" currentText={finding.discovery_process} disabled={disabled || drafting} onEdit={onEditField} />
      </FormSection>
<FormSection title={t("재현 조건 및 방법")}>
        <MarkdownField label={t("재현 절차")} value={finding.steps_to_reproduce} disabled={disabled} rows={8} ai={drafts("steps_to_reproduce")} onChange={(steps_to_reproduce) => onChange({ steps_to_reproduce })} />
        <AiEditBox field="steps_to_reproduce" currentText={finding.steps_to_reproduce} disabled={disabled || drafting} onEdit={onEditField} />
      </FormSection>

        </>
      )}
      {tab === "impact" && (
        <>
<FormSection title={t("영향 및 파생 위협")}>
        <MarkdownField label={t("영향")} required value={finding.impact} disabled={disabled} rows={5} ai={drafts("impact")} onChange={(impact) => onChange({ impact })} />
        <AiEditBox field="impact" currentText={finding.impact} disabled={disabled || drafting} onEdit={onEditField} />
        <MarkdownField label={t("파생 위협")} value={finding.derived_threats} disabled={disabled} rows={5} ai={drafts("derived_threats")} onChange={(derived_threats) => onChange({ derived_threats })} />
        <AiEditBox field="derived_threats" currentText={finding.derived_threats} disabled={disabled || drafting} onEdit={onEditField} />
      </FormSection>
<FormSection title={t("대응 방안")}>
        <TextField label={t("짧은 권고")} value={finding.short_recommendation} disabled={disabled} hint={t("개요 표에 한 줄로 들어갑니다.")} onChange={(short_recommendation) => onChange({ short_recommendation })} />
        <MarkdownField label={t("대응 방안")} required value={finding.recommendation} disabled={disabled} rows={6} ai={drafts("recommendation")} onChange={(recommendation) => onChange({ recommendation })} />
        <AiEditBox field="recommendation" currentText={finding.recommendation} disabled={disabled || drafting} onEdit={onEditField} />
        <ListField label={t("참고 자료")} value={finding.references} disabled={disabled} placeholder="https://" onChange={(references) => onChange({ references })} />
      </FormSection>
        </>
      )}
      {tab === "more" && (
        <>
<FormSection title={t("보안 설정 가이드")}>
        <MarkdownField label={t("설정 가이드")} value={finding.security_config_guide} disabled={disabled} rows={6} ai={drafts("security_config_guide")} onChange={(security_config_guide) => onChange({ security_config_guide })} />
        <AiEditBox field="security_config_guide" currentText={finding.security_config_guide} disabled={disabled || drafting} onEdit={onEditField} />
      </FormSection>
<FormSection title="ATT&CK / RoE / WSTG 연계">
        <MarkdownField label={t("연계 설명")} value={finding.roe_linkage} disabled={disabled} rows={4} ai={drafts("roe_linkage")} onChange={(roe_linkage) => onChange({ roe_linkage })} />
        <AiEditBox field="roe_linkage" currentText={finding.roe_linkage} disabled={disabled || drafting} onEdit={onEditField} />
        <ListField
          label="OWASP WSTG 항목"
          value={finding.wstg_controls}
          disabled={disabled}
          placeholder="WSTG-INPV-05"
          hint={t("이 취약점 항목과 관련된 WSTG 검증 항목 ID를 입력합니다. 예: WSTG-INPV-05, WSTG-ATHZ-02")}
          onChange={(wstg_controls) => onChange({ wstg_controls })}
        />
      </FormSection>
<FormSection title={t("재시험")}>
        <Field label={t("재시험 상태")}>
          <Select className="w-48" aria-label={t("재시험 상태")} value={finding.retest_status ?? ""} disabled={disabled} onChange={(event) => onChange({ retest_status: (event.target.value || null) as RetestStatus | null })}>
            <option value="">{t("해당 없음")}</option>
            {RETEST_STATUSES.map((status) => <option key={status} value={status}>{t(RETEST_LABEL[status])}</option>)}
          </Select>
        </Field>
        <MarkdownField label={t("재시험 메모")} value={finding.retest_notes} disabled={disabled} rows={4} onChange={(retest_notes) => onChange({ retest_notes })} />
      </FormSection>
          <Notes value={finding.notes} disabled={disabled} onChange={(notes) => onChange({ notes })} />
        </>
      )}
    </div>
  );
}
