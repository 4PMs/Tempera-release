import { useEffect, useState } from "react";
import { RotateCcw } from "@/components/ui/icons";
import { msg, t } from "@/i18n";
import { Button } from "../ui/button";
import { Field } from "../ui/field";
import { Input } from "../ui/input";
import { Segmented } from "../ui/segmented";
import { SeverityBadge } from "./fields";
import type { Severity } from "./types";

const VECTOR = /^CVSS:3\.1\/AV:[NALP]\/AC:[LH]\/PR:[NLH]\/UI:[NR]\/S:[UC]\/C:[NLH]\/I:[NLH]\/A:[NLH]$/;

/** The eight CVSS v3.1 base metrics, in vector order (FIRST specification). */
const METRICS: { key: string; label: string; values: [string, string][] }[] = [
  { key: "AV", label: msg("공격 벡터"), values: [["N", msg("네트워크")], ["A", msg("인접")], ["L", msg("로컬")], ["P", msg("물리")]] },
  { key: "AC", label: msg("공격 복잡도"), values: [["L", msg("낮음")], ["H", msg("높음")]] },
  { key: "PR", label: msg("필요 권한"), values: [["N", msg("없음")], ["L", msg("낮음")], ["H", msg("높음")]] },
  { key: "UI", label: msg("사용자 상호작용"), values: [["N", msg("없음")], ["R", msg("필요")]] },
  { key: "S", label: msg("범위"), values: [["U", msg("변경 없음")], ["C", msg("변경됨")]] },
  { key: "C", label: msg("기밀성"), values: [["N", msg("없음")], ["L", msg("낮음")], ["H", msg("높음")]] },
  { key: "I", label: msg("무결성"), values: [["N", msg("없음")], ["L", msg("낮음")], ["H", msg("높음")]] },
  { key: "A", label: msg("가용성"), values: [["N", msg("없음")], ["L", msg("낮음")], ["H", msg("높음")]] },
];

const parse = (vector: string): Record<string, string> => (VECTOR.test(vector) ? Object.fromEntries(vector.split("/").slice(1).map((part) => part.split(":") as [string, string])) : {});
const build = (picked: Record<string, string>) => (METRICS.every((metric) => picked[metric.key]) ? `CVSS:3.1/${METRICS.map((metric) => `${metric.key}:${picked[metric.key]}`).join("/")}` : "");

/** The vector as buttons per metric, or pasted as text. The score is the server's: it is computed when the document is saved. */
export function CvssEditor({ vector, score, severity, onChange, disabled }: { vector: string; score: number | null; severity: Severity; onChange: (vector: string) => void; disabled?: boolean }) {
  const [picked, setPicked] = useState(() => parse(vector));
  const [text, setText] = useState(vector);
  useEffect(() => { setPicked(parse(vector)); setText(vector); }, [vector]);
  const pick = (key: string, value: string) => {
    const next = { ...picked, [key]: value };
    setPicked(next);
    const complete = build(next);
    if (complete) onChange(complete);
  };
  const paste = (value: string) => {
    setText(value);
    if (!value.trim()) { setPicked({}); onChange(""); } else if (VECTOR.test(value.trim())) onChange(value.trim());
  };
  const invalid = Boolean(text.trim()) && !VECTOR.test(text.trim());
  return (
    <Field label="CVSS" required as="div" hint={invalid ? t("CVSS:3.1 벡터 형식이 아닙니다.") : undefined}>
      <div className="flex flex-col gap-3 rounded-md border border-border bg-background p-3">
        <div className="flex flex-wrap items-center gap-2">
          <Input value={text} disabled={disabled} placeholder="CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H" aria-label={t("CVSS 벡터")} aria-invalid={invalid} className="min-w-0 flex-1 font-mono text-xs" onChange={(event) => paste(event.target.value)} />
          <SeverityBadge severity={severity} score={score} />
          <Button type="button" variant="ghost" size="icon" disabled={disabled || (!vector && !Object.keys(picked).length)} aria-label={t("초기화")} onClick={() => { setPicked({}); setText(""); onChange(""); }}><RotateCcw /></Button>
        </div>
        <div className="grid gap-x-4 gap-y-2 sm:grid-cols-2">
          {METRICS.map((metric) => (
            <div key={metric.key} className="flex items-center justify-between gap-2">
              <span className="text-xs text-muted-foreground">{t(metric.label)} <span className="font-mono">{metric.key}</span></span>
              <Segmented size="sm" label={t(metric.label)} value={picked[metric.key] ?? ""} onChange={(value) => !disabled && pick(metric.key, value)} options={metric.values.map(([value, label]) => ({ value, label: t(label) }))} />
            </div>
          ))}
        </div>
      </div>
    </Field>
  );
}
