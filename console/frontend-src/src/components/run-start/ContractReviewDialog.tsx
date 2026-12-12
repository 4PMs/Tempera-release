import { useEffect, useState, type ReactNode } from "react";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/shadcn/dialog";
import { Button } from "@/components/ui/button";
import { t } from "@/i18n";
import { DECISION } from "../live/liveDetails";
import { setReviewer, type Review } from "./contractReview";

const Muted = ({ children }: { children: ReactNode }) => <span className="text-muted-foreground">{children}</span>;
const count = (list: unknown[] | undefined) => list?.length ?? 0;

function Roe({ c }: { c: Record<string, any> }) {
  if (!c.roe) return <>{c.roe_tier ? t("기본 제공 교전 규칙 · {tier}", { tier: c.roe_tier }) : t("사용 안 함 · 기본 제공 교전 규칙만 적용")}</>;
  const p = c.roe.impact_policy;
  const cat = p?.categories;
  return <>
    <div>RoE #{c.roe.id} v{c.roe.version} <Muted>· {String(c.roe.policy_hash || "").slice(0, 12)}</Muted></div>
    {!p ? <div><Muted>{t("Impact 정책 없음 · 영향 판정은 하지 않습니다")}</Muted></div> : <>
      <div>{t("데이터 무결성")} {t(DECISION[cat.data_integrity.decision])} · {t("업무 부작용")} {t(DECISION[cat.business_side_effects.decision])} · {t("민감 데이터")} {t(DECISION[cat.sensitive_data.decision])}</div>
      <div>{t("영향을 알 수 없는 행동")} {t(DECISION[p.unknown])} · {t("영향 신호가 없는 행동")} {t(DECISION[p.no_signal])}</div>
      {(p.safe_proof.methods.length > 0 || p.safe_proof.resources.length > 0) && <div>Safe Proof {p.safe_proof.methods.join(", ")} {p.safe_proof.resources.join(", ")}</div>}
      <div><Muted>{t("서비스 가용성·잔여 변경·시스템 변경은 아직 집행되지 않습니다")}{p.not_enforced_set.length ? ` ${t("(이 RoE에 설정됨: {n}개, 적용되지 않음)", { n: p.not_enforced_set.length })}` : ""}</Muted></div>
    </>}
  </>;
}

function Facts({ review }: { review: Review }) {
  const { contract: c, entered, draft } = review;
  const objectives: Record<string, any>[] = c.goal?.objectives ?? [];
  const goals: string[] = c.goal?.goals ?? [];
  const r = c.runtime ?? {};
  const b = c.budgets ?? {};
  const mobileTarget = c.mobile?.package_name ? `Android 앱 · ${c.mobile.package_name}` : "";
  return (
    <dl className="m-0 grid grid-cols-[9.5rem_1fr] gap-x-3 gap-y-1.5 text-[13px]">
      {([
        ["대상", <>{entered || c.target || mobileTarget || t("지정 안 함")}{entered && entered !== c.target ? <> <Muted>{t("→ 에이전트가 보는 주소 {to}", { to: c.target })}</Muted></> : null}{c.environment ? <> <Muted>· {t("환경")} {c.environment}</Muted></> : null}</>],
        ["점검 목표", goals.length
          ? goals.map((goal: string, i: number) => <div key={goal}>{goal} <Muted>{t("· Coverage {n}개", { n: count(objectives[i]?.coverage) })}{count(objectives[i]?.completion_conditions) ? ` · ${t("완료 조건 {n}개", { n: count(objectives[i].completion_conditions) })}` : ""}</Muted></div>)
          : <Muted>{t("구조화된 목표 없음")} · {draft ? t("첫 지시가 목표가 됩니다") : t("선택한 시나리오 기준")}</Muted>],
        ["범위", <>{t("대상 {a}개 · 제외 {b}개 · 금지 {c}개", { a: c.scope?.include?.length || 1, b: c.scope?.exclude?.length || 0, c: c.scope?.forbidden?.length || 0 })} <Muted>· {t("목표의 범위는 이 대상 안으로 제한됩니다")}</Muted></>],
        ["교전 규칙", <Roe c={c} />],
        ["승인", c.approval.mode === "approve" ? t("승인이 필요한 행동은 모두 사람이 승인합니다") : t("Impact 정책이 승인을 요구한 행동은 사람만 승인합니다. 그 밖의 승인 대기 행동은 AI 판정(AITL)이 맡습니다")],
        ["모델", c.model ? <>{c.model.provider} · {c.model.model}{c.model.api_key === "missing" ? <span className="text-destructive"> · {t("API 키 없음")}</span> : null}</> : <Muted>{t("모델 호출 없음 · 로컬 Android 점검")}</Muted>],
        ["실행 예산", <>{t("토큰 {a} · 병렬 Worker {b} · 시간 {c}초 · 단계 {d}", { a: b.run_token_budget == null ? t("제한 없음") : Number(b.run_token_budget).toLocaleString(), b: r.worker_count, c: r.max_run_seconds, d: r.max_steps == null ? t("제한 없음") : r.max_steps })}{r.max_steps == null && <> <Muted>· {t("목표 달성·정체·토큰 예산·정책·시간 제한에서 멈춥니다")}</Muted></>}</>],
        ["완료 기준", goals.length ? `${t("목표별 Coverage를 독립 검증이 확인할 때.")} ${objectives.some((o) => count(o.completion_conditions)) ? t("완료 조건이 있는 목표는 그 조건도 확인합니다") : ""}` : t("에이전트가 목표 달성을 보고하고 검증될 때")],
      ] as [string, ReactNode][]).map(([name, value]) => <div key={name} className="contents"><dt className="text-muted-foreground">{t(name)}</dt><dd className="m-0 min-w-0 break-words">{value}</dd></div>)}
    </dl>
  );
}

/** The Run contract the server would write for the request about to be sent. Approved rules of engagement and scope cannot be changed here. */
export function ContractReviewDialog() {
  const [pending, setPending] = useState<{ review: Review; settle: (ok: boolean) => void } | null>(null);
  useEffect(() => setReviewer((review) => new Promise<boolean>((resolve) => setPending((current) => {
    current?.settle(false);
    return { review, settle: (ok) => { setPending(null); resolve(ok); } };
  }))), []);
  if (!pending) return null;
  const { review, settle } = pending;
  return (
    <Dialog open onOpenChange={(open) => { if (!open) settle(false); }}>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto p-5 sm:max-w-2xl sm:p-6">
        <DialogHeader className="gap-1.5">
          <DialogTitle>{review.draft ? t("빠른 Run 만들기 전 확인") : t("시작 전 확인")}</DialogTitle>
          <DialogDescription>{t("서버가 이 요청으로 만들 Run 계약입니다. 승인된 교전 규칙과 범위는 여기서 바꿀 수 없습니다.")}{review.draft ? ` ${t("빠른 Run은 첫 지시를 보내면 시작하며, 이 계약은 지금 고정됩니다.")}` : ""}</DialogDescription>
        </DialogHeader>
        {review.count > 1 && <p className="m-0 text-xs text-muted-foreground">{t("Run {n}개가 같은 설정으로 만들어집니다. 첫 번째 요청 기준입니다.", { n: review.count })}</p>}
        <Facts review={review} />
        <DialogFooter>
          <Button variant="outline" onClick={() => settle(false)}>{t("취소")}</Button>
          <Button autoFocus onClick={() => settle(true)}>{review.draft ? t("만들기") : t("시작")}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
