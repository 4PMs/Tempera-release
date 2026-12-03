import { useState } from "react";
import { Plus, X } from "@/components/ui/icons";
import type { EvalCase, EvalRuleType } from "@/api/client";
import { Field } from "@/components/ui/field";
import { Sheet } from "@/components/ui/sheet";
import { Button, Message, Select, Text, TextArea } from "@/components/ui/kit";
import { RULE_LABEL, RULE_TYPES, caseProblem, isNumeric, newRuleDraft, ruleProblem, toDrafts, toRules, type RuleDraft } from "./model.ts";

/**
 * One test case in a side panel: the phrase the agent would be searching with, and the rules the result must satisfy. A case passes only when
 * every rule holds, as in promptfoo; rules about a CWE that must be found also give the case its recall and precision.
 */
export function CaseSheet({ editing, onClose, onSave, onDelete }: { editing: EvalCase | null; onClose: () => void; onSave: (question: string, rules: ReturnType<typeof toRules>) => Promise<void>; onDelete?: () => void }) {
  const [question, setQuestion] = useState(editing?.question ?? "");
  const [drafts, setDrafts] = useState<RuleDraft[]>(editing ? toDrafts(editing.rules) : [newRuleDraft()]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const problem = caseProblem(question, drafts);

  const setRule = (index: number, change: Partial<RuleDraft>) => setDrafts((current) => current.map((draft, i) => (i === index ? { ...draft, ...change } : draft)));
  const submit = async () => {
    setBusy(true); setError("");
    try { await onSave(question.trim(), toRules(drafts)); } catch (failure) { setError(failure instanceof Error ? failure.message : "저장하지 못했습니다."); } finally { setBusy(false); }
  };

  return (
    <Sheet open onClose={onClose} title={editing ? "테스트 케이스 수정" : "테스트 케이스 추가"} description={editing?.id}>
      <div className="flex flex-col gap-4">
        <Field label="검색어" required hint="에이전트가 과거 취약점 항목을 찾을 때 쓸 말을 그대로 적습니다.">
          <TextArea rowsMin={2} value={question} placeholder="예: 로그인 폼의 SQL 인젝션" onChange={(_event: unknown, change: { value: string }) => setQuestion(change.value)} />
        </Field>
        <Field label="통과 규칙" required hint="모든 규칙을 만족해야 통과합니다.">
          <div className="flex flex-col gap-2">
            {drafts.map((draft, index) => (
              <div key={index} className="flex items-start gap-2">
                <div style={{ width: 230, flex: "none" }}>
                  <Select value={draft.type} aria-label="규칙 종류" onChange={(_event: unknown, change: { value?: string | number | boolean }) => { const type = String(change.value) as EvalRuleType; setRule(index, { type, ...(isNumeric(type) !== isNumeric(draft.type) ? { value: "" } : {}) }); }}>
                    {RULE_TYPES.map((type) => <Select.Option key={type} value={type} label={RULE_LABEL[type]} />)}
                  </Select>
                </div>
                <div className="min-w-0 flex-1">
                  <Text value={draft.value} aria-label="규칙 값" placeholder={isNumeric(draft.type) ? "숫자" : "CWE-89"} onChange={(_event: unknown, change: { value: string }) => setRule(index, { value: change.value })} />
                  {draft.value && ruleProblem(draft) && <span className="text-xs opacity-70">{ruleProblem(draft)}</span>}
                </div>
                <button type="button" aria-label="규칙 삭제" disabled={drafts.length === 1} onClick={() => setDrafts((current) => current.filter((_, i) => i !== index))} className="mt-1 flex size-7 shrink-0 items-center justify-center rounded border-0 bg-transparent p-0 shadow-none outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-default disabled:opacity-30">
                  <X className="size-4" />
                </button>
              </div>
            ))}
            <div><Button appearance="secondary" label="규칙 추가" icon={<Plus className="size-4" />} disabled={drafts.length >= 10} onClick={() => setDrafts((current) => [...current, newRuleDraft()])} /></div>
          </div>
        </Field>
        {error && <Message type="error">{error}</Message>}
        {problem && question.trim() && <Message type="info">{problem}</Message>}
        <div className="flex items-center gap-2 pt-1">
          {onDelete && <Button appearance="destructive" label="삭제" disabled={busy} onClick={onDelete} />}
          <div className="ml-auto flex gap-2">
            <Button appearance="secondary" label="취소" onClick={onClose} />
            <Button appearance="primary" label="저장" disabled={busy || Boolean(problem)} onClick={() => void submit()} />
          </div>
        </div>
      </div>
    </Sheet>
  );
}
