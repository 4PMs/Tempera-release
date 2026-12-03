import { useCallback, useRef, useState } from "react";
import { api } from "../../api/client";
import { t } from "../../i18n";
import { AI_FIELDS, type AiField, type ReportDoc } from "./types";

export type DraftTarget = { field: AiField | "executive_summary"; findingId?: string };
export type Suggestion = { text: string; warnings: string[]; model: string };

/** What a field needs to offer an AI draft: the request, the answer waiting for the author's decision, and the review mark. */
export type DraftControls = {
  drafted: boolean;
  busy: boolean;
  error?: string;
  suggestion?: Suggestion;
  onRequest: () => void;
  onApply: () => void;
  onDiscard: () => void;
  onReviewed: () => void;
};

const keyOf = ({ field, findingId }: DraftTarget) => `${findingId ?? "report"}:${field}`;

/**
 * Drafts asked of the model for the open report. An answer is held as a suggestion; only `apply` puts it in the document, and the field is then
 * marked as AI-written until the author says it was reviewed. The model is sent the document as it is now, including what is not saved yet.
 */
export function useDrafts(runId: string, doc: ReportDoc | undefined, write: (target: DraftTarget, text: string) => void, review: (target: DraftTarget) => void) {
  const docRef = useRef(doc);
  docRef.current = doc;
  const [busy, setBusy] = useState<Set<string>>(new Set());
  const [suggestions, setSuggestions] = useState<Record<string, Suggestion>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});

  const request = useCallback(async (target: DraftTarget) => {
    const key = keyOf(target);
    if (!docRef.current) return;
    setBusy((current) => new Set(current).add(key));
    setErrors(({ [key]: _gone, ...rest }) => rest);
    try {
      const reply = await api.draftReport(runId, target.field, target.findingId ?? null, docRef.current);
      setSuggestions((current) => ({ ...current, [key]: { text: reply.draft, warnings: reply.warnings ?? [], model: reply.model } }));
    } catch (cause) {
      setErrors((current) => ({ ...current, [key]: cause instanceof Error ? cause.message : t("초안을 받지 못했습니다.") }));
    } finally {
      setBusy((current) => { const next = new Set(current); next.delete(key); return next; });
    }
  }, [runId]);

  const discard = useCallback((target: DraftTarget) => setSuggestions(({ [keyOf(target)]: _gone, ...rest }) => rest), []);
  const apply = useCallback((target: DraftTarget) => {
    const suggestion = suggestions[keyOf(target)];
    if (!suggestion) return;
    write(target, suggestion.text);
    discard(target);
  }, [suggestions, write, discard]);

  /** Ask for every empty drafted field of a finding, one after another: the provider is not hit with five requests at once. */
  const requestEmpty = useCallback(async (findingId: string) => {
    const finding = docRef.current?.findings.find((item) => item.id === findingId);
    if (!finding) return;
    for (const field of AI_FIELDS) if (!finding[field].trim()) await request({ field, findingId });
  }, [request]);

  /** Edit an existing field with a natural-language instruction. The result is a suggestion like a draft. */
  const editField = useCallback(async (target: DraftTarget, instruction: string, currentText: string) => {
    const key = keyOf(target);
    if (!docRef.current) return;
    setBusy((current) => new Set(current).add(key));
    setErrors(({ [key]: _gone, ...rest }) => rest);
    try {
      const reply = await api.editReportField(runId, target.field, target.findingId ?? null, instruction, currentText, docRef.current);
      setSuggestions((current) => ({ ...current, [key]: { text: reply.draft, warnings: reply.warnings ?? [], model: reply.model } }));
    } catch (cause) {
      setErrors((current) => ({ ...current, [key]: cause instanceof Error ? cause.message : t("편집 결과를 받지 못했습니다.") }));
    } finally {
      setBusy((current) => { const next = new Set(current); next.delete(key); return next; });
    }
  }, [runId]);

  const controls = (target: DraftTarget, drafted: boolean): DraftControls => {
    const key = keyOf(target);
    return {
      drafted, busy: busy.has(key), error: errors[key], suggestion: suggestions[key],
      onRequest: () => void request(target), onApply: () => apply(target), onDiscard: () => discard(target), onReviewed: () => review(target),
    };
  };
  return { controls, requestEmpty, editField, anyBusy: busy.size > 0 };
}
