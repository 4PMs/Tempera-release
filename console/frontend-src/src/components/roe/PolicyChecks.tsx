import { useState } from "react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Segmented } from "@/components/ui/segmented";
import { actionName, POLICY_VERDICT_LABEL } from "./model";
import type { TestResult } from "./evaluate";
import type { Problem, Section } from "./problems";
import { Mark } from "./RoeSimulator";

const SECTION_WORD: Record<Section, string> = { basic: "기본 정보", targets: "대상 범위", actions: "행위 권한", limits: "운영 제한", exceptions: "예외 규칙", tests: "테스트" };
const WORD = POLICY_VERDICT_LABEL;
type TestFilter = "all" | "passed" | "failed";

/**
 * What is wrong with the policy and whether its tests still pass (Cerbos's Problems and Test results): a problem names its section and
 * takes you there, a failed test shows what it expected and what it got and opens the simulator on that request.
 */
export function PolicyChecks({ problems, tests, onGo, onTrace }: { problems: Problem[]; tests: TestResult[]; onGo: (section: Section, field?: string) => void; onTrace: (test: TestResult["test"]) => void }) {
  const [view, setView] = useState<"problems" | "tests">("problems");
  const [filter, setFilter] = useState<TestFilter>("all");
  const errors = problems.filter((problem) => problem.level === "error").length;
  const passed = tests.filter((item) => item.passed).length;
  const shownTests = tests.filter((item) => filter === "all" || (filter === "passed" ? item.passed : !item.passed));

  return (
    <section aria-label={t("문제와 테스트 결과")} className="rounded-lg border border-border bg-card">
      <div className="flex flex-wrap items-center gap-2 border-b border-border px-3 py-2">
        <Segmented size="sm" label={t("문제와 테스트 결과")} value={view} onChange={setView} options={[
          { value: "problems", label: t("문제"), count: problems.length },
          { value: "tests", label: t("테스트 결과"), count: tests.length > 0 ? `${passed}/${tests.length}` : 0 },
        ]} />
        <span className={cn("ml-auto text-xs", errors > 0 ? "text-destructive" : "text-muted-foreground")} role="status">
          {errors > 0 ? t("오류 {n}개", { n: errors }) : problems.length > 0 ? t("경고만 있음") : t("문제 없음")}
        </span>
      </div>
      <div className="max-h-72 overflow-auto">
        {view === "problems" ? (
          problems.length === 0 ? <p className="m-0 px-4 py-6 text-center text-sm text-muted-foreground">{t("승인을 막는 문제가 없습니다")}</p> : (
            <ul className="m-0 list-none p-0">
              {problems.map((problem) => (
                <li key={problem.id} className="border-b border-border last:border-b-0">
                  <button type="button" onClick={() => onGo(problem.section, problem.fields?.[0])} className="flex w-full flex-col items-start gap-0.5 border-0 bg-transparent px-3 py-2 text-left text-sm shadow-none hover:bg-accent/40">
                    <span className="flex items-center gap-2 text-xs"><span className={cn("font-medium", problem.level === "error" ? "text-destructive" : "text-muted-foreground")}>{problem.level === "error" ? t("오류") : t("경고")}</span><span className="text-muted-foreground">{t(SECTION_WORD[problem.section])}</span></span>
                    <span>{problem.text}</span>
                  </button>
                </li>
              ))}
            </ul>
          )
        ) : tests.length === 0 ? <p className="m-0 px-4 py-6 text-center text-sm text-muted-foreground">{t("테스트 케이스 없음")}</p> : (
          <div>
            <div className="px-3 py-2">
              <Segmented size="sm" label={t("결과 거르기")} value={filter} onChange={setFilter} options={[{ value: "all", label: t("전체") }, { value: "passed", label: t("통과"), count: passed }, { value: "failed", label: t("실패"), count: tests.length - passed }]} />
            </div>
            <ul className="m-0 list-none p-0">
              {shownTests.map(({ test, got, passed: ok }) => (
                <li key={test.id} className="flex items-start gap-2 border-t border-border px-3 py-2 text-sm">
                  <span className={cn("w-8 shrink-0 pt-0.5 text-xs font-medium", !ok && "text-destructive")}>{ok ? t("통과") : t("실패")}</span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate"><span className="font-mono text-xs">{test.target}</span> · {t(actionName(test.action))}</span>
                    <span className="block text-xs text-muted-foreground">{t("기대 판정")} <span className="inline-flex items-center gap-1 align-middle"><Mark verdict={test.expect} />{t(WORD[test.expect])}</span>{!ok && <> · {t("실제 판정")} <span className="inline-flex items-center gap-1 align-middle"><Mark verdict={got} />{t(WORD[got])}</span></>}</span>
                  </span>
                  <Button type="button" variant="ghost" size="sm" onClick={() => onTrace(test)}>{t("경로")}</Button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </section>
  );
}
