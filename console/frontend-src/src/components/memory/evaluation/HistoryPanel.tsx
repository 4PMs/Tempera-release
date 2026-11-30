import type { EvalRunInfo } from "@/api/client";
import { Button, Message, Table } from "@/components/ui/kit";
import { absTime, relTime } from "../knowledge/shared";
import { decimal, passRateChange, percent } from "./model.ts";

const nowrap = { whiteSpace: "nowrap" as const };

/**
 * Every evaluation of this environment, newest first, as Langfuse lists experiments: when, which harness, and its scores. The last column says
 * how the pass rate moved from the evaluation before it, which is what a harness change is judged by.
 */
export function HistoryPanel({ runs, busy, onOpen, onDelete }: { runs: EvalRunInfo[]; busy: boolean; onOpen: (run: EvalRunInfo) => void; onDelete: (run: EvalRunInfo) => void }) {
  if (runs.length === 0) return <Message type="info">아직 평가한 기록이 없습니다. 위에서 하네스를 고르고 "평가 실행"을 누르세요.</Message>;
  return (
    <Table stripeRows headType="inline">
      <Table.Head>
        <Table.HeadCell>평가 시각</Table.HeadCell>
        <Table.HeadCell>하네스</Table.HeadCell>
        <Table.HeadCell>통과</Table.HeadCell>
        <Table.HeadCell>이전 대비</Table.HeadCell>
        <Table.HeadCell>재현율</Table.HeadCell>
        <Table.HeadCell>정밀도</Table.HeadCell>
        <Table.HeadCell>프롬프트</Table.HeadCell>
        <Table.HeadCell>{" "}</Table.HeadCell>
      </Table.Head>
      <Table.Body>
        {runs.map((run, index) => {
          const change = passRateChange(run.summary, runs[index + 1]?.summary);
          return (
            <Table.Row key={run.id} data={run} onClick={() => onOpen(run)}>
              <Table.Cell style={nowrap}><span title={absTime(run.created_at)}>{relTime(run.created_at)} · {new Date(run.created_at).toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit" })}</span></Table.Cell>
              <Table.Cell style={nowrap}><strong>{run.harness_label}</strong></Table.Cell>
              <Table.Cell style={nowrap}>{run.summary.passed}/{run.summary.cases} <span style={{ opacity: 0.65 }}>({percent(run.summary.pass_rate)})</span></Table.Cell>
              <Table.Cell style={nowrap}>{change ?? <span style={{ opacity: 0.5 }}>—</span>}</Table.Cell>
              <Table.Cell style={nowrap}>{percent(run.summary.recall)}</Table.Cell>
              <Table.Cell style={nowrap}>{percent(run.summary.precision)}</Table.Cell>
              <Table.Cell style={nowrap}>평균 {decimal(run.summary.prompt_words)}단어</Table.Cell>
              <Table.Cell style={nowrap}>
                <span onClick={(event) => event.stopPropagation()}><Button appearance="subtle" label="삭제" disabled={busy} onClick={() => onDelete(run)} /></span>
              </Table.Cell>
            </Table.Row>
          );
        })}
      </Table.Body>
    </Table>
  );
}
