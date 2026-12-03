import type { EvalCase } from "@/api/client";
import { Badge } from "@/components/ui/badge";
import { Button, Message, Table } from "@/components/ui/kit";
import { ruleText } from "./model.ts";

const nowrap = { whiteSpace: "nowrap" as const };

/**
 * The test cases of the environment, as promptfoo lists its tests: what is asked and what must hold. The last column is how each did in the
 * latest evaluation, so a failing case can be found here as well as in the history.
 */
export function CasesPanel({ cases, latest, busy, onOpen, onAdd, onGenerate }: { cases: EvalCase[]; latest: Map<string, boolean> | null; busy: boolean; onOpen: (testCase: EvalCase) => void; onAdd: () => void; onGenerate: () => void }) {
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <Button appearance="primary" label="테스트 케이스 추가" disabled={busy} onClick={onAdd} />
        <Button appearance="secondary" label="인덱스에서 만들기" disabled={busy} onClick={onGenerate} />
        <span className="ml-auto text-sm opacity-70">테스트 케이스 {cases.length}</span>
      </div>
      {cases.length === 0 ? (
        <Message type="info">아직 테스트 케이스가 없습니다. "인덱스에서 만들기"를 누르면 인덱싱된 CWE마다 테스트 케이스 하나가 만들어집니다.</Message>
      ) : (
        <Table stripeRows headType="inline">
          <Table.Head>
            <Table.HeadCell>검색어</Table.HeadCell>
            <Table.HeadCell>통과 규칙</Table.HeadCell>
            <Table.HeadCell>최근 평가</Table.HeadCell>
          </Table.Head>
          <Table.Body>
            {cases.map((testCase) => (
              <Table.Row key={testCase.id} data={testCase} onClick={() => onOpen(testCase)}>
                <Table.Cell><span style={{ fontWeight: 600 }}>{testCase.question}</span></Table.Cell>
                <Table.Cell>{testCase.rules.map(ruleText).join(" · ")}</Table.Cell>
                <Table.Cell style={nowrap}>
                  {latest == null || !latest.has(testCase.id) ? <span style={{ opacity: 0.5 }}>—</span> : latest.get(testCase.id) ? <Badge tone="neutral">통과</Badge> : <Badge tone="warning">실패</Badge>}
                </Table.Cell>
              </Table.Row>
            ))}
          </Table.Body>
        </Table>
      )}
    </div>
  );
}
