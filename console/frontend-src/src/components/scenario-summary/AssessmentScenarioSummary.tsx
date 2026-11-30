import { useState } from "react";
import { t } from "@/i18n";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Table } from "@/components/ui/kit";
import type { PageRun } from "../run-history/types";
import { formatRelativeTime } from "../../utils/format";

const CONCLUSION: Record<string, string> = {
  finding_confirmed: "발견 확인", no_finding: "발견 없음", inconclusive: "결론 보류", blocked: "조사 차단됨",
};
const REVIEW: Record<string, string> = { pending: "사람 검토 대기", accepted: "평가 승인됨", rejected: "평가 반려됨" };
/** Rows shown until "더 보기" is pressed: a long list of Runs is not read in one go. */
const SHOWN = 8;

const reviewTone = (run: PageRun) => !run.assessment ? "neutral" : run.assessment.review_status === "accepted" ? "success" : run.assessment.review_status === "rejected" ? "danger" : "warning";

/** The scenario's normal pentest view. Benchmark success metrics live in the experiment view. */
export function AssessmentScenarioSummary({ runs, onOpenRun, onOpenExperiment, allRuns = false }: { runs: PageRun[]; onOpenRun: (run: PageRun) => void; onOpenExperiment?: () => void; allRuns?: boolean }) {
  const [all, setAll] = useState(false);
  const assessments = runs
    .filter((run) => run.run_profile === "assessment" || (!run.run_profile && run.assessment))
    .sort((a, b) => (b.started_at ?? "").localeCompare(a.started_at ?? ""));
  const shown = all ? assessments : assessments.slice(0, SHOWN);
  return (
    <div className="flex flex-col gap-3">
      {onOpenExperiment && runs.length > 0 && <div className="flex justify-end"><Button type="button" size="sm" onClick={onOpenExperiment}>{t("실험·비교 지표")}</Button></div>}
      {assessments.length ? (
        <Table stripeRows headType="inline">
          <Table.Head>
            <Table.HeadCell>{allRuns ? t("시나리오") : "Run"}</Table.HeadCell>
            <Table.HeadCell>{t("모델")}</Table.HeadCell>
            <Table.HeadCell>{t("결론")}</Table.HeadCell>
            <Table.HeadCell>{t("검토")}</Table.HeadCell>
            <Table.HeadCell align="right">{t("시작")}</Table.HeadCell>
          </Table.Head>
          <Table.Body>
            {shown.map((run) => (
              <Table.Row key={run.run_id} data={run} onClick={() => onOpenRun(run)}>
                <Table.Cell>
                  <div style={{ minWidth: 0 }}>
                    <span style={{ display: "block" }}>{allRuns ? run.scenario ?? run.run_id : run.run_id}</span>
                    {allRuns && <code style={{ opacity: 0.7 }} title={run.run_id}>{run.run_id.slice(0, 12)}…</code>}
                  </div>
                </Table.Cell>
                <Table.Cell style={{ whiteSpace: "nowrap" }}>{run.model ?? "—"}</Table.Cell>
                <Table.Cell style={{ whiteSpace: "nowrap" }}>{run.assessment ? t(CONCLUSION[run.assessment.conclusion] ?? "결론 보류") : "—"}</Table.Cell>
                <Table.Cell style={{ whiteSpace: "nowrap" }}><Badge tone={reviewTone(run)}>{run.assessment ? t(REVIEW[run.assessment.review_status ?? "pending"] ?? "사람 검토 대기") : t("평가 진행 중")}</Badge></Table.Cell>
                <Table.Cell align="right" style={{ whiteSpace: "nowrap" }}><time dateTime={run.started_at ?? undefined}>{formatRelativeTime(run.started_at)}</time></Table.Cell>
              </Table.Row>
            ))}
          </Table.Body>
        </Table>
      ) : <p className="m-0 py-10 text-center text-sm text-muted-foreground">{t(allRuns ? "평가 Run이 없습니다." : "이 시나리오의 평가 Run이 없습니다.")}</p>}
      {assessments.length > SHOWN && <div className="flex justify-center"><Button type="button" variant="ghost" size="sm" onClick={() => setAll((value) => !value)}>{all ? t("접기") : `${t("더 보기")} (${assessments.length - SHOWN})`}</Button></div>}
    </div>
  );
}
