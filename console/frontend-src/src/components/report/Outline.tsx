import { ArrowDown, ArrowUp, BookOpen, FileText, LayoutList, ListChecks, NotebookText, Plus, Sparkles, Trash2, X } from "@/components/ui/icons";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Button } from "../ui/button";
import { Popover } from "../ui/popover";
import { RowContextMenu } from "../ui/row-context-menu";
import { TONE_TEXT } from "../ui/badge";
import type { Selection } from "./Overview";
import { missingFields, missingSection, SECTION_IDS, SECTION_LABEL, SEVERITY_LABEL, STATUS_LABEL, type Derived, type LibraryItem, type ReportDoc, type ScoredFinding, type Status } from "./types";

/** The state of a part of the report as a mark: a ring while it is being written, solid grey when it waits for review, orange when it must be redone, green when it is final. */
const STATUS_MARK: Record<Status, string> = {
  in_progress: "border border-muted-foreground/70 bg-transparent",
  ready_for_review: "bg-muted-foreground/70",
  needs_improvement: "bg-warning-solid",
  finished: "bg-success-solid",
};

function Row({ active, onClick, status, icon, children, trailing, hint }: { active: boolean; onClick: () => void; status?: Status; icon?: React.ReactNode; children: React.ReactNode; trailing?: React.ReactNode; hint?: string }) {
  return (
    <button type="button" onClick={onClick} aria-current={active ? "true" : undefined} title={[status ? t(STATUS_LABEL[status]) : null, hint ?? null].filter(Boolean).join(" · ") || undefined}
      className={cn("flex h-9 w-full items-center gap-3 rounded-md border-0 bg-transparent px-3 text-left text-sm shadow-none outline-none transition-colors hover:bg-accent focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring", active && "bg-accent font-medium")}>
      <span className="grid size-5 shrink-0 place-items-center text-muted-foreground" aria-hidden>{status ? <i className={cn("size-2.5 rounded-full", STATUS_MARK[status])} /> : icon}</span>
      <span className="min-w-0 flex-1 truncate">{children}</span>
      {trailing}
    </button>
  );
}

/** How many required fields of a part are still empty: a thing left to do, so it is the one number in red. */
const Gaps = ({ names }: { names: string[] }) => (names.length ? <span className="shrink-0 text-sm tabular-nums text-destructive" title={`${t("비어 있는 필수 항목")}: ${names.join(", ")}`}>{names.length}</span> : null);

const Count = ({ n }: { n: number }) => <span className="shrink-0 text-sm tabular-nums text-muted-foreground">{n}</span>;

const Caption = ({ children, action }: { children: string; action?: React.ReactNode }) => (
  <div className="flex h-8 items-center justify-between px-3 pt-4 text-sm font-medium text-muted-foreground"><span>{children}</span>{action}</div>
);

/** The report's table of contents as an editor sidebar (SysReptor): every section and finding with its status, then the appendices read from the Run. */
export function Outline({ doc, findings, derived, library, selection, onSelect, onAdd, onAddFromLibrary, onDeleteLibrary, onMove, onDelete, disabled }: {
  doc: ReportDoc; findings: ScoredFinding[]; derived: Derived; library: LibraryItem[]; selection: Selection; onSelect: (selection: Selection) => void; onAdd: () => void;
  onAddFromLibrary: (item: LibraryItem) => void; onDeleteLibrary: (item: LibraryItem) => void; onMove: (id: string, direction: -1 | 1) => void; onDelete: (id: string) => void; disabled?: boolean;
}) {
  const is = (kind: Selection["kind"], id?: string) => selection.kind === kind && (!id || (selection as { id?: string }).id === id);
  const scored = new Map(findings.map((item) => [item.id, item]));
  return (
    <nav aria-label={t("리포트 구성")} className="flex min-h-0 w-72 shrink-0 flex-col overflow-y-auto border-r border-border px-3 pb-6 pt-3">
      <Row active={is("overview")} onClick={() => onSelect({ kind: "overview" })} icon={<LayoutList className="size-4" />}>{t("개요")}</Row>
      <Row active={is("document")} onClick={() => onSelect({ kind: "document" })} icon={<FileText className="size-4" />}>{t("문서")}</Row>
      <Caption>{t("섹션")}</Caption>
      {SECTION_IDS.map((id) => <Row key={id} active={is("section", id)} status={doc.sections[id].status} trailing={<Gaps names={missingSection(doc, id)} />} onClick={() => onSelect({ kind: "section", id })}>{t(SECTION_LABEL[id])}</Row>)}
      <Caption action={
        <Popover align="start" side="right" trigger={({ open, toggle }) => <Button type="button" variant="ghost" size="icon" className="size-6" disabled={disabled} aria-label={t("취약점 항목 추가")} aria-expanded={open} onClick={toggle}><Plus /></Button>} className="w-72">
          {(close) => (
            <div role="menu" className="flex max-h-80 flex-col gap-0.5 overflow-y-auto">
              <button type="button" role="menuitem" onClick={() => { close(); onAdd(); }} className="flex h-8 items-center gap-2 rounded-md border-0 bg-transparent px-2 text-left text-sm shadow-none hover:bg-accent [&_svg]:size-4"><Plus />{t("빈 취약점 항목")}</button>
              <p className="m-0 flex items-center gap-1.5 px-2 pt-2 text-xs font-medium text-muted-foreground"><BookOpen className="size-3.5" />{t("라이브러리")}</p>
              {library.map((item) => (
                <div key={item.library_id} className="group flex items-center rounded-md hover:bg-accent">
                  <button type="button" role="menuitem" onClick={() => { close(); onAddFromLibrary(item); }} className="flex h-8 min-w-0 flex-1 items-center truncate border-0 bg-transparent px-2 text-left text-sm shadow-none">{item.title}</button>
                  <button type="button" aria-label={`${item.title} ${t("삭제")}`} onClick={() => onDeleteLibrary(item)} className="mr-1 grid size-6 place-items-center rounded border-0 bg-transparent p-0 text-muted-foreground opacity-0 shadow-none hover:text-foreground focus-visible:opacity-100 group-hover:opacity-100 [&_svg]:size-3.5"><X /></button>
                </div>
              ))}
              {!library.length && <p className="m-0 px-2 py-2 text-xs text-muted-foreground">{t("저장한 항목이 없습니다")}</p>}
            </div>
          )}
        </Popover>
      }>{`${t("취약점 항목")} ${doc.findings.length}`}</Caption>
      {doc.findings.map((finding, index) => {
        const row = scored.get(finding.id);
        return (
          <RowContextMenu key={finding.id} title={finding.title || t("제목 없음")} entries={[
            { label: t("위로 이동"), icon: ArrowUp, disabled: disabled || index === 0, onSelect: () => onMove(finding.id, -1) },
            { label: t("아래로 이동"), icon: ArrowDown, disabled: disabled || index === doc.findings.length - 1, onSelect: () => onMove(finding.id, 1) },
            "separator",
            { label: t("취약점 항목 삭제"), icon: Trash2, disabled, onSelect: () => onDelete(finding.id) },
          ]}>
            <div onKeyDown={(event) => { if (event.key === "Delete" && !disabled) onDelete(finding.id); }}>
              <Row active={is("finding", finding.id)} status={finding.status} hint={t("우클릭이나 Delete 키로 이동·삭제")} onClick={() => onSelect({ kind: "finding", id: finding.id })}
                trailing={<span className="flex items-center gap-2"><Gaps names={missingFields(finding)} /><span className="shrink-0 text-sm tabular-nums text-muted-foreground" title={t(SEVERITY_LABEL[row?.severity ?? "info"])}>{row?.cvss_score != null ? row.cvss_score.toFixed(1) : ""}</span></span>}>
                <span className="tabular-nums text-muted-foreground">{index + 1}.</span> {finding.title || t("제목 없음")}{finding.ai_drafts.length > 0 && <Sparkles className={cn("ml-1 inline size-3", TONE_TEXT.purple)} aria-label={t("AI 초안 · 검토 필요")} />}
              </Row>
            </div>
          </RowContextMenu>
        );
      })}
      <Caption>{t("작업")}</Caption>
      <Row active={is("work", "methodology")} onClick={() => onSelect({ kind: "work", id: "methodology" })} trailing={<span className="text-sm tabular-nums text-muted-foreground">{doc.methodology.filter((item) => item.checked).length}/{doc.methodology.length}</span>} icon={<ListChecks className="size-4" />}>{t("시험 범위")}</Row>
      <Row active={is("work", "notes")} onClick={() => onSelect({ kind: "work", id: "notes" })} trailing={<span className="text-sm tabular-nums text-muted-foreground">{doc.notes.length || ""}</span>} icon={<NotebookText className="size-4" />}>{t("메모")}</Row>
      <Caption>{t("부록 · 읽기 전용")}</Caption>
      <Row active={is("appendix", "wstg")} onClick={() => onSelect({ kind: "appendix", id: "wstg" })} trailing={<Count n={new Set(findings.flatMap((item) => item.wstg_controls ?? [])).size} />}>{t("OWASP WSTG 커버리지")}</Row>
      <Row active={is("appendix", "not_reached")} onClick={() => onSelect({ kind: "appendix", id: "not_reached" })} trailing={<Count n={derived.not_reached.length} />}>{t("검토 대상·미도달 항목")}</Row>
      <Row active={is("appendix", "roe")} onClick={() => onSelect({ kind: "appendix", id: "roe" })} trailing={<Count n={derived.roe.categories.length} />}>{t("교전 규칙")}</Row>
      <Row active={is("appendix", "attack")} onClick={() => onSelect({ kind: "appendix", id: "attack" })} trailing={<Count n={derived.action_total} />}>{t("ATT&CK · 단계")}</Row>
    </nav>
  );
}
