import type { HarnessComponent } from "@/api/client";
import { Field } from "@/components/ui/field";
import { Button, Message, Select, Text, TextArea } from "@/components/ui/kit";
import { SEVERITY_LABEL, SEVERITY_ORDER, TEMPLATE_FIELDS, cweText, parseCwes, problems } from "./model.ts";

const choose = (set: (value: string) => void) => (_event: unknown, change: { value?: string | number | boolean }) => set(String(change.value));
const FIELD_HELP: Record<string, string> = {
  index: "순번", title: "취약점 항목 제목", severity: "심각도", cwe: "CWE 번호", technique: "ATT&CK 기법", scenario: "시나리오", run: "Run", environment: "환경 이름", evidence: "증거",
};
const TOP_K = [1, 3, 5, 10, 15, 20, 30, 50];
const MIN_SCORE = [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7];
const MAX_CHARS = [1000, 2000, 4000, 8000, 16000];

/** The form of the selected component. Each edit goes straight into the draft; nothing is saved until the harness is. */
export function ComponentEditor({ component, onName, onParams }: { component: HarnessComponent; onName: (name: string) => void; onParams: (params: Record<string, unknown>) => void }) {
  const p = component.params;
  const issues = problems(component);
  return (
    <div className="flex min-w-0 flex-col gap-5">
      <Field label="이름" required>
        <Text value={component.name} onChange={(_event: unknown, change: { value: string }) => onName(change.value)} />
      </Field>

      {component.type === "retrieval" && (
        <>
          <Field label="검색 질의">
            <TextArea rowsMin={2} value={String(p["query"] ?? "")} placeholder="confirmed vulnerabilities in {environment}" onChange={(_event: unknown, change: { value: string }) => onParams({ query: change.value })} />
          </Field>
          <div className="grid grid-cols-2 gap-4">
            <Field label="가져올 청크 수">
              <Select value={String(p["top_k"])} onChange={choose((value) => onParams({ top_k: Number(value) }))}>
                {[...new Set([...TOP_K, Number(p["top_k"])])].sort((a, b) => a - b).map((n) => <Select.Option key={n} value={String(n)} label={String(n)} />)}
              </Select>
            </Field>
            <Field label="최소 유사도">
              <Select value={String(p["min_score"])} onChange={choose((value) => onParams({ min_score: Number(value) }))}>
                {[...new Set([...MIN_SCORE, Number(p["min_score"])])].sort((a, b) => a - b).map((n) => <Select.Option key={n} value={String(n)} label={n === 0 ? "제한 없음" : `${Math.round(n * 100)}% 이상`} />)}
              </Select>
            </Field>
          </div>
        </>
      )}

      {component.type === "filter" && (
        <>
          <Field label="최소 심각도">
            <Select value={String(p["min_severity"] ?? "")} onChange={choose((value) => onParams({ min_severity: value }))}>
              <Select.Option value="" label="조건 없음" />
              {SEVERITY_ORDER.map((severity) => <Select.Option key={severity} value={severity} label={`${SEVERITY_LABEL[severity]} 이상`} />)}
            </Select>
          </Field>
          <Field label="포함할 CWE">
            <Text value={cweText(p["include_cwe"])} placeholder="CWE-89, CWE-79" onChange={(_event: unknown, change: { value: string }) => onParams({ include_cwe: parseCwes(change.value) })} />
          </Field>
          <Field label="제외할 CWE">
            <Text value={cweText(p["exclude_cwe"])} placeholder="CWE-209" onChange={(_event: unknown, change: { value: string }) => onParams({ exclude_cwe: parseCwes(change.value) })} />
          </Field>
        </>
      )}

      {component.type === "format" && (
        <>
          <Field label="청크 형식">
            <div className="mb-2 flex flex-wrap items-center gap-1">
              {TEMPLATE_FIELDS.map((name) => (
                <Button key={name} appearance="subtle" label={`{${name}}`} title={FIELD_HELP[name]} onClick={() => onParams({ template: `${String(p["template"] ?? "")}{${name}}` })} />
              ))}
              {String(p["template"] ?? "") !== "" && <Button appearance="subtle" label="기본 형식으로" onClick={() => onParams({ template: "" })} />}
            </div>
            <TextArea rowsMin={5} value={String(p["template"] ?? "")} placeholder={"{index}. {title} [{severity}] {cwe}"} onChange={(_event: unknown, change: { value: string }) => onParams({ template: change.value })} />
          </Field>
          <Field label="컨텍스트 최대 길이">
            <Select value={String(p["max_chars"])} onChange={choose((value) => onParams({ max_chars: Number(value) }))}>
              {[...new Set([...MAX_CHARS, Number(p["max_chars"])])].sort((a, b) => a - b).map((n) => <Select.Option key={n} value={String(n)} label={`${n.toLocaleString("ko-KR")}자`} />)}
            </Select>
          </Field>
        </>
      )}

      {component.type === "instruction" && (
        <>
          <Field label="위치">
            <Select value={String(p["position"] ?? "before")} onChange={choose((value) => onParams({ position: value }))}>
              <Select.Option value="before" label="컨텍스트 앞" />
              <Select.Option value="after" label="컨텍스트 뒤" />
            </Select>
          </Field>
          <Field label="내용" required hint={`${String(p["text"] ?? "").length.toLocaleString("ko-KR")} / 4,000자`}>
            <TextArea rowsMin={8} value={String(p["text"] ?? "")} placeholder="에이전트에게 전할 지시" onChange={(_event: unknown, change: { value: string }) => onParams({ text: change.value })} />
          </Field>
        </>
      )}

      {issues.map((message) => <Message key={message} type="warning">{message}</Message>)}
    </div>
  );
}
