import { t } from "@/i18n";
import { Input } from "../ui/input";
import { Checkbox } from "../ui/field";
import { formatDateTimeWithYear } from "../../utils/format";
import { FormSection, ListField, MarkdownField, PersonFields, StatusSelect, TextField } from "./fields";
import type { DraftControls } from "./useDrafts";
import { RunFacts } from "./RunFactsStrip";
import { SECTION_LABEL, type Derived, type ReportDoc, type SectionId, type VersionInfo } from "./types";

type Props = { doc: ReportDoc; disabled?: boolean; onChange: (change: (doc: ReportDoc) => ReportDoc, now?: boolean) => void };

/** The status and owner of a section, where SysReptor puts them: the toolbar of the section. */
export function SectionHeader({ id, doc, disabled, onChange }: Props & { id: SectionId }) {
  const state = doc.sections[id];
  const set = (patch: Partial<typeof state>, now = false) => onChange((current) => ({ ...current, sections: { ...current.sections, [id]: { ...current.sections[id], ...patch } } }), now);
  return (
    <div className="flex flex-wrap items-center gap-2">
      <h2 className="m-0 min-w-0 flex-1 text-base font-semibold">{t(SECTION_LABEL[id])}</h2>
      <StatusSelect value={state.status} disabled={disabled} onChange={(status) => set({ status }, true)} />
      <Input value={state.assigned_to} disabled={disabled} placeholder={t("담당자")} aria-label={t("담당자")} className="w-36" onChange={(event) => set({ assigned_to: event.target.value })} />
    </div>
  );
}

export function SummarySection(props: Props & { ai: DraftControls; derived: Derived }) {
  const { doc, disabled, onChange, ai, derived } = props;
  return (
    <div className="flex flex-col gap-4">
      <SectionHeader id="executive_summary" {...props} />
      <RunFacts doc={doc} derived={derived} />
      <FormSection>
        <MarkdownField label={t("요약")} required value={doc.executive_summary} disabled={disabled} rows={14} ai={ai} onChange={(executive_summary) => onChange((current) => ({ ...current, executive_summary }))} />
      </FormSection>
    </div>
  );
}

export function ScopeSection(props: Props) {
  const { doc, disabled, onChange } = props;
  const scope = doc.scope;
  const set = (patch: Partial<typeof scope>) => onChange((current) => ({ ...current, scope: { ...current.scope, ...patch } }));
  return (
    <div className="flex flex-col gap-4">
      <SectionHeader id="scope" {...props} />
      <FormSection>
        <MarkdownField label={t("목표")} value={scope.objective} disabled={disabled} rows={4} onChange={(objective) => set({ objective })} />
        <MarkdownField label={t("범위")} required value={scope.text} disabled={disabled} rows={8} onChange={(text) => set({ text })} />
        <MarkdownField label={t("범위 제외")} value={scope.out_of_scope} disabled={disabled} rows={4} onChange={(out_of_scope) => set({ out_of_scope })} />
        <ListField label={t("대상")} value={scope.targets} disabled={disabled} placeholder="https://target" onChange={(targets) => set({ targets })} />
        <div className="grid gap-3 sm:grid-cols-3">
          <TextField label={t("시작일")} type="date" required value={scope.start_date} disabled={disabled} onChange={(start_date) => set({ start_date })} />
          <TextField label={t("종료일")} type="date" required value={scope.end_date} disabled={disabled} onChange={(end_date) => set({ end_date })} />
          <TextField label={t("소요 시간(분)")} value={scope.duration_sec == null ? "" : String(Math.round(scope.duration_sec / 60))} disabled hint={t("Run의 실행 시간입니다.")} onChange={() => undefined} />
        </div>
      </FormSection>
    </div>
  );
}

export function InfoSection(props: Props & { versions: VersionInfo[] }) {
  const { doc, disabled, onChange, versions } = props;
  const set = (patch: Partial<ReportDoc>) => onChange((current) => ({ ...current, ...patch }));
  return (
    <div className="flex flex-col gap-4">
      <SectionHeader id="info" {...props} />
      <FormSection>
        <TextField label={t("제목")} required value={doc.title} disabled={disabled} onChange={(title) => set({ title })} />
        <div className="grid gap-3 sm:grid-cols-2">
          <TextField label={t("고객")} required value={doc.customer} disabled={disabled} onChange={(customer) => set({ customer })} />
          <TextField label={t("리포트 날짜")} type="date" value={doc.report_date} disabled={disabled} onChange={(report_date) => set({ report_date })} />
          <TextField label={t("기밀 등급")} value={doc.classification} disabled={disabled} placeholder={t("예: 대외비")} onChange={(classification) => set({ classification })} />
        </div>
        <Checkbox checked={doc.is_retest} disabled={disabled} onChange={(is_retest) => set({ is_retest })}>{t("재시험 리포트")}</Checkbox>
      </FormSection>
      <FormSection title={t("작성자와 검토자")}>
        <PersonFields label={t("책임 작성자")} value={doc.lead} disabled={disabled} onChange={(lead) => set({ lead })} />
        <PersonFields label={t("검토자")} value={doc.reviewer} disabled={disabled} onChange={(reviewer) => set({ reviewer })} />
      </FormSection>
      <FormSection title={t("문서 이력")}>
        {versions.length ? (
          <table className="w-full text-sm">
            <thead><tr className="text-left text-xs text-muted-foreground"><th className="py-1 pr-3 font-medium">{t("버전")}</th><th className="pr-3 font-medium">{t("날짜")}</th><th className="pr-3 font-medium">{t("설명")}</th><th className="font-medium">{t("작성자")}</th></tr></thead>
            <tbody>{versions.map((item) => <tr key={item.version} className="border-t border-border"><td className="py-1.5 pr-3 tabular-nums">v{item.version}</td><td className="pr-3 whitespace-nowrap">{formatDateTimeWithYear(item.created_at)}</td><td className="pr-3">{item.description || "—"}</td><td>{item.created_by}</td></tr>)}</tbody>
          </table>
        ) : <p className="m-0 text-sm text-muted-foreground">{t("저장한 버전이 없습니다.")}</p>}
      </FormSection>
    </div>
  );
}
