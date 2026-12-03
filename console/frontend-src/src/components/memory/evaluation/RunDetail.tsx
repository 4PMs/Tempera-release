import { useMemo } from "react";
import type { EvalCaseResult, EvalRun, EvalRunInfo } from "@/api/client";
import { Badge } from "@/components/ui/badge";
import { Breadcrumbs, Button, Message, Select, Table } from "@/components/ui/kit";
import { SeverityBadge, absTime } from "../knowledge/shared";
import { CHANGE_LABEL, compareRuns, decimal, failuresFirst, passRateChange, percent, ruleText } from "./model.ts";

const nowrap = { whiteSpace: "nowrap" as const };

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div title={hint} className="min-w-[7rem]">
      <div className="text-xs opacity-65">{label}</div>
      <div className="text-lg font-semibold tabular-nums">{value}</div>
    </div>
  );
}

/** What is under one case in the table: each rule with whether it held, and the chunks the harness returned. */
function CaseDetail({ result }: { result: EvalCaseResult }) {
  return (
    <Table.Row>
      <Table.Cell colSpan={8}>
        <div className="grid gap-6 py-2" style={{ gridTemplateColumns: "minmax(16rem, 1fr) minmax(20rem, 1.4fr)" }}>
          <div>
            <div className="mb-1 text-xs font-semibold opacity-70">규칙</div>
            <ul className="m-0 flex list-none flex-col gap-1 p-0 text-sm">
              {result.rules.map((rule) => (
                <li key={`${rule.type}:${rule.value}`} className="flex items-baseline gap-2">
                  <span className="w-4 shrink-0 text-center font-semibold" aria-label={rule.passed ? "통과" : "실패"}>{rule.passed ? "✓" : "✕"}</span>
                  <span style={{ fontWeight: rule.passed ? 400 : 600 }}>{ruleText(rule)}</span>
                  <span className="opacity-60">· {rule.detail}</span>
                </li>
              ))}
            </ul>
          </div>
          <div>
            <div className="mb-1 text-xs font-semibold opacity-70">하네스가 돌려준 청크 {result.chunks.length}</div>
            {result.chunks.length === 0 ? <span className="text-sm opacity-70">남은 청크가 없습니다.</span> : (
              <ul className="m-0 flex list-none flex-col gap-1 p-0 text-sm">
                {result.chunks.map((chunk, index) => (
                  <li key={chunk.id ?? index} className="flex items-center gap-2">
                    <span className="w-4 shrink-0 text-xs tabular-nums opacity-60">{index + 1}</span>
                    <SeverityBadge severity={chunk.severity ?? undefined} />
                    <span className="min-w-0 flex-1 truncate">{chunk.title}</span>
                    <span className="shrink-0 font-mono text-xs opacity-65">{chunk.cwe_id}</span>
                    {chunk.score != null && <span className="shrink-0 text-xs tabular-nums opacity-65">{Math.round(chunk.score * 100)}%</span>}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </Table.Cell>
    </Table.Row>
  );
}

/**
 * One evaluation opened, as promptfoo shows a result table: the scores at the top, then every case with whether it passed, failures first.
 * Choosing an earlier evaluation to compare with adds a column that says which cases got worse and which got better.
 */
export function RunDetail({ run, baseline, others, baselineId, onBaseline, onBack, onDelete, busy }: {
  run: EvalRun;
  baseline: EvalRun | null;
  others: EvalRunInfo[];
  baselineId: string;
  onBaseline: (id: string) => void;
  onBack: () => void;
  onDelete: () => void;
  busy: boolean;
}) {
  const s = run.summary;
  const diff = useMemo(() => (baseline ? compareRuns(run.results, baseline.results) : null), [run, baseline]);
  const rows = useMemo(() => failuresFirst(run.results), [run]);
  const change = passRateChange(s, baseline?.summary);
  return (
    <div className="flex flex-col gap-4">
      <Breadcrumbs onClick={(event: { preventDefault: () => void }, data: { to: string }) => { event.preventDefault(); if (data.to === "#history") onBack(); }}>
        <Breadcrumbs.Item label="평가 이력" to="#history" />
        <Breadcrumbs.Item label={`${absTime(run.created_at)} · ${run.harness_label}`} to="#current" />
      </Breadcrumbs>

      <div className="flex flex-wrap items-end gap-x-8 gap-y-3 rounded-lg border border-border bg-card px-5 py-4">
        <Stat label="통과" value={`${s.passed}/${s.cases} (${percent(s.pass_rate)})`} />
        <Stat label="재현율" value={percent(s.recall)} hint="있어야 할 CWE를 실제로 찾은 비율" />
        <Stat label="정밀도" value={percent(s.precision)} hint="돌려준 청크 중 있어야 할 CWE에 해당하는 비율" />
        <Stat label="평균 프롬프트" value={`${decimal(s.prompt_words)}단어`} />
        <Stat label="평균 청크" value={`${decimal(s.chunks)}개`} />
        <div className="ml-auto flex items-center gap-2">
          <Button appearance="destructive" label="이 평가 삭제" disabled={busy} onClick={onDelete} />
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <span className="text-sm opacity-70">비교</span>
        <Select inline value={baselineId} onChange={(_event: unknown, data: { value?: string | number | boolean }) => onBaseline(String(data.value))} style={{ width: 300, flex: "none" }} aria-label="비교할 평가">
          <Select.Option value="" label="비교 안 함" />
          {others.map((other) => <Select.Option key={other.id} value={other.id} label={`${absTime(other.created_at)} · ${other.harness_label} · ${percent(other.summary.pass_rate)}`} />)}
        </Select>
        {diff && (
          <span className="text-sm">
            통과율 <strong>{change ?? "—"}</strong> · 통과→실패 <strong>{diff.regressed}</strong>건 · 실패→통과 <strong>{diff.fixed}</strong>건
          </span>
        )}
      </div>

      {rows.length === 0 ? <Message type="info">이 평가에는 테스트 케이스가 없습니다.</Message> : (
        <Table stripeRows headType="inline" rowExpansion="single">
          <Table.Head>
            <Table.HeadCell>결과</Table.HeadCell>
            <Table.HeadCell>검색어</Table.HeadCell>
            <Table.HeadCell>규칙</Table.HeadCell>
            <Table.HeadCell>청크</Table.HeadCell>
            <Table.HeadCell>재현율</Table.HeadCell>
            <Table.HeadCell>정밀도</Table.HeadCell>
            <Table.HeadCell>단어</Table.HeadCell>
            {diff && <Table.HeadCell>이전 대비</Table.HeadCell>}
          </Table.Head>
          <Table.Body>
            {rows.map((result) => {
              const held = result.rules.filter((rule) => rule.passed).length;
              const kind = diff?.changes.get(result.case_id);
              return (
                <Table.Row key={result.case_id} data={result} expansionRow={<CaseDetail result={result} />}>
                  <Table.Cell style={nowrap}>{result.passed ? <Badge tone="neutral">통과</Badge> : <Badge tone="warning">실패</Badge>}</Table.Cell>
                  <Table.Cell><span style={{ fontWeight: 600 }}>{result.question}</span></Table.Cell>
                  <Table.Cell style={nowrap}>{held}/{result.rules.length} 충족</Table.Cell>
                  <Table.Cell style={nowrap}>{result.chunk_count}</Table.Cell>
                  <Table.Cell style={nowrap}>{percent(result.recall)}</Table.Cell>
                  <Table.Cell style={nowrap}>{percent(result.precision)}</Table.Cell>
                  <Table.Cell style={nowrap}>{result.prompt_words}</Table.Cell>
                  {diff && <Table.Cell style={nowrap}>{kind === "regressed" ? <Badge tone="warning">{CHANGE_LABEL.regressed}</Badge> : kind === "fixed" ? <Badge tone="info">{CHANGE_LABEL.fixed}</Badge> : <span style={{ opacity: 0.6 }}>{kind ? CHANGE_LABEL[kind] : ""}</span>}</Table.Cell>}
                </Table.Row>
              );
            })}
          </Table.Body>
        </Table>
      )}
    </div>
  );
}
