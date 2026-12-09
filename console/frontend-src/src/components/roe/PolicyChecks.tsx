import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import type { Problem, Section } from "./problems";

/** What is wrong with the policy: a problem names its section and takes you there. The policy is judged by the Runtime, so nothing here tries to predict a verdict. */
export function PolicyChecks({ problems, onGo }: { problems: Problem[]; onGo: (section: Section, field?: string) => void }) {
  const errors = problems.filter((problem) => problem.level === "error").length;
  return (
    <section aria-label={t("경고")} className="rounded-lg border border-border bg-card">
      <div className="flex items-center justify-between gap-2 border-b border-border px-3 py-2">
        <h3 className="m-0 text-sm font-medium">{t("경고")}{problems.length > 0 && <span className="ml-1.5 text-muted-foreground">{problems.length}</span>}</h3>
        <span className={cn("text-xs", errors > 0 ? "text-destructive" : "text-muted-foreground")} role="status">
          {errors > 0 ? t("오류 {n}개", { n: errors }) : problems.length > 0 ? t("경고만 있음") : t("경고 없음")}
        </span>
      </div>
      <div className="max-h-72 overflow-auto">
        {problems.length === 0 ? <p className="m-0 px-4 py-6 text-center text-sm text-muted-foreground">{t("경고가 없습니다")}</p> : (
          <ul className="m-0 list-none p-0">
            {problems.map((problem) => (
              <li key={problem.id} className="border-b border-border last:border-b-0">
                <button type="button" onClick={() => onGo(problem.section, problem.fields?.[0])} className="flex w-full flex-col items-start gap-0.5 border-0 bg-transparent px-3 py-2 text-left text-sm shadow-none hover:bg-accent/40 focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-ring">
                  <span className={cn("text-xs font-medium", problem.level === "error" ? "text-destructive" : "text-muted-foreground")}>{problem.level === "error" ? t("오류") : t("경고")}</span>
                  <span>{problem.text}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
