import { t } from "@/i18n";
import { KpiCard } from "../ui/kpi-card";
import { Table as KitTable } from "@/components/ui/kit";
import { SeverityBadge, StatusBadge } from "./fields";
import { missingFields, missingSection, SECTION_IDS, SECTION_LABEL, SEVERITIES, SEVERITY_LABEL, type Derived, type ReportDoc, type ScoredFinding, type SectionId } from "./types";

export type Selection = { kind: "overview" } | { kind: "section"; id: SectionId } | { kind: "finding"; id: string } | { kind: "appendix"; id: "not_reached" | "roe" | "attack" | "wstg" } | { kind: "document" } | { kind: "work"; id: "methodology" | "notes" };


/** The report at a glance, the way Ghostwriter's report page lists its findings: who owns what, in which state, and what is still empty. */
export function Overview({ doc, findings, derived, onOpen }: { doc: ReportDoc; findings: ScoredFinding[]; derived: Derived; onOpen: (selection: Selection) => void }) {
  const items = [...SECTION_IDS.map((id) => doc.sections[id].status), ...doc.findings.map((finding) => finding.status)];
  const finished = items.filter((status) => status === "finished").length;
  const empty = SECTION_IDS.reduce((sum, id) => sum + missingSection(doc, id).length, 0) + doc.findings.reduce((sum, finding) => sum + missingFields(finding).length, 0);
  const pendingAi = doc.ai_drafts.length + doc.findings.reduce((sum, finding) => sum + finding.ai_drafts.length, 0);
  const scored = new Map(findings.map((item) => [item.id, item]));
  const anyOwner = doc.findings.some((finding) => finding.assigned_to);
  const severityLine = SEVERITIES.filter((severity) => derived.severity_counts[severity] > 0).map((severity) => `${t(SEVERITY_LABEL[severity])} ${derived.severity_counts[severity]}`).join(" · ");
  return (
    <div className="flex flex-col gap-4">
      <div className={`grid grid-cols-2 gap-4 ${pendingAi > 0 ? "lg:grid-cols-4" : "lg:grid-cols-3"}`}>
        <KpiCard label={t("취약점 항목")} value={String(doc.findings.length)} detail={severityLine || undefined} />
        <KpiCard label={t("확정")} value={String(finished)} detail={t("섹션·취약점 항목 {n}개 중", { n: items.length })} />
        <KpiCard label={t("작성 필요")} value={String(empty)} detail={t("비어 있는 필수 항목")} tone={empty > 0 ? "problem" : undefined} />
        {pendingAi > 0 && <KpiCard label={t("AI 검토")} value={String(pendingAi)} detail={t("사람 확인 대기")} tone="problem" />}
      </div>

      <KitTable stripeRows>
        <KitTable.Head>
          <KitTable.HeadCell width={48}>#</KitTable.HeadCell>
          <KitTable.HeadCell>{t("취약점 항목")}</KitTable.HeadCell>
          <KitTable.HeadCell>{t("심각도")}</KitTable.HeadCell>
          <KitTable.HeadCell>{t("상태")}</KitTable.HeadCell>
          {anyOwner && <KitTable.HeadCell>{t("담당자")}</KitTable.HeadCell>}
          <KitTable.HeadCell align="right">{t("작성 필요")}</KitTable.HeadCell>
        </KitTable.Head>
        <KitTable.Body>
          {doc.findings.map((finding, index) => {
            const row = scored.get(finding.id);
            const gaps = missingFields(finding);
            return (
              <KitTable.Row key={finding.id} data={finding} onClick={() => onOpen({ kind: "finding", id: finding.id })}>
                <KitTable.Cell>{index + 1}</KitTable.Cell>
                <KitTable.Cell><div className="min-w-[6rem] line-clamp-2">{finding.title || t("제목 없음")}</div></KitTable.Cell>
                <KitTable.Cell style={{ whiteSpace: "nowrap" }}><SeverityBadge severity={row?.severity ?? "info"} score={row?.cvss_score} /></KitTable.Cell>
                <KitTable.Cell style={{ whiteSpace: "nowrap" }}><StatusBadge status={finding.status} /></KitTable.Cell>
                {anyOwner && <KitTable.Cell>{finding.assigned_to || "—"}</KitTable.Cell>}
                <KitTable.Cell align="right" style={{ whiteSpace: "nowrap" }}>{gaps.length || "—"}</KitTable.Cell>
              </KitTable.Row>
            );
          })}
          {!doc.findings.length && <KitTable.Row><KitTable.Cell colSpan={6}>{t("취약점 항목이 없습니다. 이 Run이 목표에 도달하지 못했거나 직접 추가할 수 있습니다.")}</KitTable.Cell></KitTable.Row>}
        </KitTable.Body>
      </KitTable>

      <details className="group">
        <summary className="mb-2 cursor-pointer text-sm text-muted-foreground">{t("섹션별 상태")}</summary>
      <KitTable stripeRows>
        <KitTable.Head>
          <KitTable.HeadCell>{t("섹션")}</KitTable.HeadCell>
          <KitTable.HeadCell>{t("상태")}</KitTable.HeadCell>
          <KitTable.HeadCell>{t("담당자")}</KitTable.HeadCell>
          <KitTable.HeadCell align="right">{t("작성 필요")}</KitTable.HeadCell>
        </KitTable.Head>
        <KitTable.Body>
          {SECTION_IDS.map((id) => (
            <KitTable.Row key={id} data={id} onClick={() => onOpen({ kind: "section", id })}>
              <KitTable.Cell>{t(SECTION_LABEL[id])}</KitTable.Cell>
              <KitTable.Cell style={{ whiteSpace: "nowrap" }}><StatusBadge status={doc.sections[id].status} /></KitTable.Cell>
              <KitTable.Cell>{doc.sections[id].assigned_to || "—"}</KitTable.Cell>
              <KitTable.Cell align="right">{missingSection(doc, id).length || "—"}</KitTable.Cell>
            </KitTable.Row>
          ))}
        </KitTable.Body>
      </KitTable>
      </details>
    </div>
  );
}
