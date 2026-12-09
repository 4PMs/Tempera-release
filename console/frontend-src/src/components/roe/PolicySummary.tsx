import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import type { EnforcementState } from "./enforcement";

/** One section of the form: how far it is (`done`, still `required`, left at its `default`, or in `error`) and where to go to change it. */
export type SummarySection = { id: string; label: string; value: string; state: "done" | "required" | "default" | "error"; onGo: () => void };

const MARK: Record<SummarySection["state"], { glyph: string; word: string; tone: string }> = {
  done: { glyph: "✓", word: "완료", tone: "text-success" },
  required: { glyph: "●", word: "필수 남음", tone: "text-foreground" },
  default: { glyph: "○", word: "기본값", tone: "text-muted-foreground" },
  error: { glyph: "!", word: "오류", tone: "text-destructive" },
};
/** `quiet`: still to be filled in, not yet attempted. The checklist above already says what is left, so it is listed here only once the customer saves or asks to be taken to it. */
export type SummaryIssue = { id: string; text: string; quiet?: boolean; onGo?: () => void };

/**
 * The policy as it will run, beside the form: what the customer has set, how much of it the Runtime enforces, the approval state and what
 * still has to be fixed before a Run can use it. It states and counts; the form is where anything is changed.
 */
export function PolicySummary({ title, status, sections, counts, issues }: {
  title: string; status: string; sections: SummarySection[]; counts: Record<EnforcementState, number> | undefined; issues: SummaryIssue[];
}) {
  return (
    <section aria-label={t(title)} className="rounded-lg border border-border bg-card">
      <header className="flex items-center justify-between gap-2 px-4 pt-3"><h3 className="m-0 text-sm font-medium">{t(title)}</h3><span className="text-xs text-muted-foreground">{status}</span></header>
      <ul className="m-0 list-none px-2 py-2 text-sm">
        {sections.map((section) => {
          const mark = MARK[section.state];
          return <li key={section.id}><button type="button" onClick={section.onGo} className="grid w-full grid-cols-[1rem_6.5rem_minmax(0,1fr)] items-baseline gap-x-2 rounded-md px-2 py-1.5 text-left hover:bg-accent/40 focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-ring">
            <span aria-hidden className={cn("text-center text-xs font-semibold", mark.tone)}>{mark.glyph}</span>
            <span className={cn("font-medium", section.state === "default" && "text-muted-foreground")}>{t(section.label)}<span className="sr-only"> ({t(mark.word)})</span></span>
            <span className={cn("min-w-0 break-words", section.state === "default" ? "text-muted-foreground" : section.state === "error" ? "text-destructive" : "")}>{section.value}</span>
          </button></li>;
        })}
      </ul>
      {counts && counts.recorded_only + counts.unsupported + counts.verification_required > 0 && <ul className="m-0 flex list-none flex-col gap-1 border-t border-border px-4 py-3 text-sm">
        {counts.verification_required > 0 && <li className="flex items-baseline justify-between"><span>{t("확인 필요")}</span><span className="tabular-nums">{counts.verification_required}</span></li>}
        {counts.recorded_only + counts.unsupported > 0 && <li className="flex items-baseline justify-between"><span>{t("적용 안 됨")}</span><span className="tabular-nums">{counts.recorded_only + counts.unsupported}</span></li>}
      </ul>}
      {issues.some((issue) => !issue.quiet) || issues.length === 0 ? <div className="border-t border-border px-4 py-3" aria-live="polite">
        <h4 className="m-0 mb-1.5 text-xs font-medium text-muted-foreground">{t("실행 전 해결할 것")}</h4>
        {issues.length === 0
          ? <p className="m-0 text-sm text-muted-foreground">{t("해결할 문제가 없습니다")}</p>
          : <ul className="m-0 flex list-none flex-col gap-1.5 p-0 text-sm">{issues.filter((issue) => !issue.quiet).map((issue) => <li key={issue.id}>{issue.onGo
            ? <button type="button" onClick={issue.onGo} className="w-full rounded-sm text-left text-destructive underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">{issue.text}</button>
            : <span className="text-destructive">{issue.text}</span>}</li>)}</ul>}
      </div> : null}
    </section>
  );
}
