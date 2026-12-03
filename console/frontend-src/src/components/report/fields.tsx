import { useState, type ReactNode } from "react";
import { Select as KitSelect } from "@/components/ui/kit";
import { CheckCheck, LoaderCircle, Plus, Sparkles, TriangleAlert, X } from "@/components/ui/icons";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { Field } from "../ui/field";
import { Input, Select, Textarea } from "../ui/input";
import { Segmented } from "../ui/segmented";
import { MessageResponse } from "../ui/ai/message";
import type { DraftControls } from "./useDrafts";
import { SEVERITY_LABEL, SEVERITY_TONE, STATUSES, STATUS_LABEL, STATUS_TONE, type Severity, type Status } from "./types";

type Common = { label: string; disabled?: boolean; required?: boolean; hint?: ReactNode; className?: string };

export function StatusBadge({ status }: { status: Status }) {
  return <Badge tone={STATUS_TONE[status]}>{t(STATUS_LABEL[status])}</Badge>;
}

export function SeverityBadge({ severity, score }: { severity: Severity; score?: number | null }) {
  return <Badge tone={SEVERITY_TONE[severity]}>{t(SEVERITY_LABEL[severity])}{score != null && <span className="tabular-nums">{score.toFixed(1)}</span>}</Badge>;
}

export function StatusSelect({ value, onChange, disabled, label }: { value: Status; onChange: (value: Status) => void; disabled?: boolean; label?: string }) {
  return (
    <KitSelect inline aria-label={label ?? t("상태")} value={value} disabled={disabled} onChange={(_event: unknown, change: { value?: string | number | boolean }) => onChange(String(change.value) as Status)} style={{ width: 150, flex: "none" }}>
      {STATUSES.map((status) => <KitSelect.Option key={status} value={status} label={t(STATUS_LABEL[status])} />)}
    </KitSelect>
  );
}

export function TextField({ label, value, onChange, disabled, required, hint, className, placeholder, type = "text", mono }: Common & { value: string; onChange: (value: string) => void; placeholder?: string; type?: "text" | "date" | "email"; mono?: boolean }) {
  return (
    <Field label={label} required={required} hint={hint} className={className}>
      <Input type={type} value={value} disabled={disabled} placeholder={placeholder} className={mono ? "font-mono text-xs" : undefined} onChange={(event) => onChange(event.target.value)} />
    </Field>
  );
}

/** Markdown the author writes, with the rendered text one tab away (SysReptor's markdown field). With `ai`, a draft can be asked for; it waits as a suggestion until the author applies it. */
export function MarkdownField({ label, value, onChange, disabled, required, hint, className, rows = 6, ai }: Common & { value: string; onChange: (value: string) => void; rows?: number; ai?: DraftControls }) {
  const [mode, setMode] = useState<"write" | "preview">("write");
  return (
    <Field label={label} required={required} hint={hint} className={className} as="div">
      <div className="flex flex-col gap-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <Segmented size="sm" label={`${label} ${t("보기")}`} value={mode} onChange={setMode} options={[{ value: "write", label: t("작성") }, { value: "preview", label: t("미리보기") }]} />
          {ai && (
            <Button type="button" variant="ghost" size="sm" className="h-6 px-2 text-xs" disabled={disabled || ai.busy} onClick={ai.onRequest}>
              {ai.busy ? <LoaderCircle className="animate-spin" /> : <Sparkles />}{ai.busy ? t("초안 작성 중…") : t("AI 초안")}
            </Button>
          )}
          {ai?.drafted && (
            <>
              <Badge tone="purple">{t("AI 초안 · 검토 필요")}</Badge>
              <Button type="button" variant="ghost" size="sm" className="h-6 px-2 text-xs" disabled={disabled} onClick={ai.onReviewed}><CheckCheck />{t("검토 완료")}</Button>
            </>
          )}
        </div>
        {mode === "write"
          ? <Textarea value={value} disabled={disabled} rows={rows} aria-label={label} className="font-mono text-sm" onChange={(event) => onChange(event.target.value)} />
          : <div className="min-h-24 rounded-md border border-border bg-card px-3 py-2 text-sm">{value.trim() ? <MessageResponse>{value}</MessageResponse> : <span className="text-muted-foreground">{t("비어 있음")}</span>}</div>}
        {ai?.error && <p role="alert" className="m-0 text-xs text-destructive">{ai.error}</p>}
        {ai?.suggestion && (
          <div className="flex flex-col gap-2 rounded-md border border-primary/40 bg-primary/5 p-3" aria-label={t("AI 초안 제안")}>
            <div className="flex items-center gap-2 text-xs text-muted-foreground"><Sparkles className="size-3.5" />{t("AI 초안 제안")} · {ai.suggestion.model}</div>
            <div className="max-h-64 overflow-y-auto text-sm"><MessageResponse>{ai.suggestion.text}</MessageResponse></div>
            {ai.suggestion.warnings.length > 0 && (
              <ul className="m-0 flex list-none flex-col gap-1 p-0 text-xs text-destructive">
                {ai.suggestion.warnings.map((warning) => <li key={warning} className="flex items-start gap-1.5"><TriangleAlert className="mt-0.5 size-3.5 shrink-0" />{warning}</li>)}
              </ul>
            )}
            <div className="flex items-center gap-2">
              <Button type="button" size="sm" disabled={disabled} onClick={ai.onApply}>{value.trim() ? t("바꿔 넣기") : t("적용")}</Button>
              <Button type="button" variant="ghost" size="sm" onClick={ai.onDiscard}>{t("버리기")}</Button>
            </div>
          </div>
        )}
      </div>
    </Field>
  );
}

/** A list of one-line values: affected components, references. */
export function ListField({ label, value, onChange, disabled, required, hint, className, placeholder }: Common & { value: string[]; onChange: (value: string[]) => void; placeholder?: string }) {
  const set = (index: number, next: string) => onChange(value.map((item, at) => (at === index ? next : item)));
  return (
    <Field label={label} required={required} hint={hint} className={className} as="div">
      <div className="flex flex-col gap-1.5">
        {value.map((item, index) => (
          <div key={index} className="flex items-center gap-1.5">
            <Input value={item} disabled={disabled} placeholder={placeholder} aria-label={`${label} ${index + 1}`} onChange={(event) => set(index, event.target.value)} />
            <Button type="button" variant="ghost" size="icon" disabled={disabled} aria-label={t("삭제")} onClick={() => onChange(value.filter((_, at) => at !== index))}><X /></Button>
          </div>
        ))}
        <Button type="button" variant="outline" size="sm" disabled={disabled} className="self-start" onClick={() => onChange([...value, ""])}><Plus />{t("추가")}</Button>
      </div>
    </Field>
  );
}

export function PersonFields({ label, value, onChange, disabled }: { label: string; value: { name: string; email: string }; onChange: (value: { name: string; email: string }) => void; disabled?: boolean }) {
  return (
    <fieldset className="m-0 grid min-w-0 gap-3 border-0 p-0 sm:grid-cols-2">
      <legend className="mb-1.5 p-0 text-sm font-medium">{label}</legend>
      <TextField label={t("이름")} value={value.name} disabled={disabled} onChange={(name) => onChange({ ...value, name })} />
      <TextField label={t("이메일")} type="email" value={value.email} disabled={disabled} onChange={(email) => onChange({ ...value, email })} />
    </fieldset>
  );
}

export function FormSection({ title, children, className }: { title?: string; children: ReactNode; className?: string }) {
  return (
    <section className={cn("flex flex-col gap-4 rounded-lg border border-border bg-card p-4", className)}>
      {title && <h3 className="m-0 text-sm font-semibold">{title}</h3>}
      {children}
    </section>
  );
}
