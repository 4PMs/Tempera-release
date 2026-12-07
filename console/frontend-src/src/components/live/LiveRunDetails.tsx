import { useEffect, useState, type ReactNode } from "react";
import { t } from "@/i18n";
import { api } from "../../api/client";
import { reasonLabel, endedOnReservation, type OrchestrationView } from "./orchestration";
import { APPROVAL, counted, DECISION, INTENT_STATE, JUDGEMENT, KIND, kindsIn, POLICY_DECIDED, PROOF_STATE, VERIFICATION_STATE, yesNo } from "./liveDetails";

type Any = Record<string, any>;
type Data = { contract: Any | null; usage: Any | null; view: (OrchestrationView & Any) | null; trace: Any | null; compliance: Any | null; findings: Any | null };

const POLL_MS = 4000;
const NONE = "측정되지 않음";
const num = (value: unknown) => (value == null ? t(NONE) : Number(value).toLocaleString());
const cnt = (value: number | null | undefined, unit: string) => counted(value, unit, t(NONE));
const short = (value: unknown) => (value ? String(value).slice(0, 12) : "—");
const Muted = ({ children }: { children: ReactNode }) => <span className="text-muted-foreground">{children}</span>;
const Failed = ({ what }: { what: string }) => <Muted>{t("{what}을(를) 불러오지 못했습니다", { what: t(what) })}</Muted>;
const Facts = ({ rows }: { rows: [string, ReactNode][] }) => (
  <dl className="m-0 grid grid-cols-[9.5rem_1fr] gap-x-3 gap-y-1">
    {rows.map(([name, value]) => <div key={name} className="contents"><dt className="text-muted-foreground">{t(name)}</dt><dd className="m-0 min-w-0 break-words">{value}</dd></div>)}
  </dl>
);
const Section = ({ title, note, children }: { title: string; note?: ReactNode; children: ReactNode }) => (
  <section className="mt-3 first:mt-0"><h3 className="mb-1 mt-0 text-xs font-medium">{t(title)}{note && <span className="ml-1 font-normal text-muted-foreground">{note}</span>}</h3>{children}</section>
);

function Contract({ c }: { c: Any | null }) {
  if (!c) return <Failed what="시작 계약" />;
  if (!c.available) return <Muted>{t("이 Run에는 시작 계약 파일이 없습니다")}</Muted>;
  const goals: string[] = c.goal?.goals ?? [];
  const p = c.roe?.impact_policy;
  const r = c.runtime ?? {};
  const b = c.budgets ?? {};
  const cat = p?.categories;
  return <>
    <Facts rows={[
      ["환경", c.environment ? c.environment : <Muted>{t("연결된 환경 없음")}</Muted>],
      ["대상", <>{c.target || "—"} <Muted>{t("· 제외 {n}개 · 금지 {m}개", { n: c.scope?.exclude?.length ?? 0, m: c.scope?.forbidden?.length ?? 0 })}</Muted></>],
      ["점검 목표", goals.length ? goals.map((goal, i) => <div key={goal}>{goal} <Muted>{t("· Coverage {n}개", { n: (c.goal.objectives?.[i]?.coverage ?? []).length })}</Muted></div>) : c.goal?.description || "—"],
      ["교전 규칙", !c.roe ? <Muted>{t("사용 안 함 · 기본 제공 교전 규칙만 적용")}</Muted> : <>
        <div>RoE #{c.roe.id} v{c.roe.version} <Muted>{t("· 스냅샷 {id}", { id: short(c.roe.policy_hash) })}</Muted></div>
        {!p ? <div><Muted>{t("Impact 정책 없음 · 영향 판정은 하지 않습니다")}</Muted></div> : <>
          <div>{t("데이터 무결성")} {t(DECISION[cat.data_integrity.decision])} · {t("업무 부작용")} {t(DECISION[cat.business_side_effects.decision])} · {t("민감 데이터")} {t(DECISION[cat.sensitive_data.decision])}</div>
          <div>{t("영향을 알 수 없는 행동")} {t(DECISION[p.unknown])} · {t("영향 신호가 없는 행동")} {t(DECISION[p.no_signal])}</div>
          {(p.safe_proof.methods.length > 0 || p.safe_proof.resources.length > 0) && <div>Safe Proof {p.safe_proof.methods.join(", ")} {p.safe_proof.resources.join(", ")}</div>}
          <div><Muted>{t("서비스 가용성·잔여 변경·시스템 변경은 집행되지 않습니다")}{p.not_enforced_set.length ? ` ${t("(이 RoE에 설정된 {n}개는 적용되지 않음)", { n: p.not_enforced_set.length })}` : ""}</Muted></div>
        </>}
      </>],
      ["모델", `${c.model?.provider || "—"} · ${c.model?.model || "—"}`],
      ["제한", t("토큰 {a} · 병렬 Worker {b} · 시간 {c}초 · 단계 {d}", { a: b.run_token_budget == null ? t("제한 없음") : num(b.run_token_budget), b: r.worker_count ?? "—", c: r.max_run_seconds ?? "—", d: r.max_steps == null ? t("제한 없음") : r.max_steps })],
    ]} />
    <div className="mt-1"><Muted>{t("시작할 때 확정된 값입니다. 이후에 RoE를 고치거나 지시를 보내도 이 Run의 계약은 바뀌지 않습니다")}</Muted></div>
  </>;
}

/** Consumed and reserved are different things: reserved is what a call in flight has set aside, consumed is what the providers reported. */
function Tokens({ d }: { d: Data }) {
  const u = d.usage;
  if (!u) return <Failed what="토큰 사용량" />;
  const ledger = d.view?.model_usage?.budget_state;
  const budget = ledger?.configured ?? (Number.isInteger(u.budget) ? u.budget : d.contract?.budgets?.run_token_budget);
  const used = ledger?.used ?? u.total_tokens;
  const available = ledger ? ledger.remaining : Number.isInteger(budget) && used != null ? Math.max(0, budget - used) : null;
  const m = d.view?.model_usage ?? {};
  const costUsd = m.cost_usd ?? u.cost_usd;
  const costComplete = m.cost_usd != null ? m.cost_complete : u.cost_complete;
  return <>
    <Facts rows={[
      ["예산", budget ? num(budget) : <Muted>{t("예산 없음")}</Muted>],
      ["소비", <>{num(used)} <Muted>{t("· 입력 {a} · 출력 {b} · 캐시 읽기 {c}", { a: num(u.prompt_tokens), b: num(u.completion_tokens), c: num(u.cache_read_tokens) })}</Muted></>],
      ["예약 중", ledger ? num(ledger.reserved) : <Muted>{t("측정되지 않음 (Run이 끝나면 기록)")}</Muted>],
      ["가용", available == null ? t(NONE) : num(available)],
      ["예산 소진", ledger ? (ledger.exhausted ? t("예") : t("아니오")) : <Muted>{t(NONE)}</Muted>],
      ["모델 호출", <>{cnt(u.calls_total, t("회"))} <Muted>{t("· 실패 {a} · 재시도 {b}", { a: cnt(u.failed_calls, t("회")), b: cnt(u.retries, t("회")) })}</Muted></>],
      ["API 비용", costUsd == null ? t(NONE) : `$${costUsd}${costComplete ? "" : ` ${t("(일부 호출만 측정)")}`}`],
    ]} />
    {endedOnReservation(ledger) && <div className="mt-1"><Muted>{t("예산 {a} 중 {b}만 소비했지만 종료됐습니다. 모델을 부르기 전에 요청 크기와 출력 여유를 예약하는데, 그 양이 남은 {c}을 넘으면 호출하지 않고 멈춥니다. 예약한 양 자체는 기록되지 않습니다", { a: num(ledger?.configured), b: num(ledger?.used), c: num(ledger?.remaining) })}</Muted></div>}
  </>;
}

function Intents({ view }: { view: Data["view"] }) {
  if (!view) return <Failed what="Intent 상태" />;
  if (!view.available) return <Muted>{t("이 Run에는 Intent 기록이 없습니다")}</Muted>;
  const intents: Any[] = view.intents ?? [];
  if (!intents.length) return <Muted>{t("아직 계획된 Intent가 없습니다")}</Muted>;
  return <table className="w-full border-collapse">
    <thead><tr className="text-left text-muted-foreground">{["Intent", "상태", "Worker", "완료 검증"].map((head) => <th key={head} className="py-0.5 pr-2 font-normal">{t(head)}</th>)}</tr></thead>
    <tbody>{intents.map((i) => {
      const c = i.completion;
      return <tr key={i.intent_id} className="border-t border-border align-top">
        <td className="py-0.5 pr-2">{i.intent_id}{i.methodology_id && <> <Muted>({i.methodology_id})</Muted></>}</td>
        <td className="px-2 py-0.5">{i.state === "open" && i.waiting_on?.length ? t("대기 · 선행 {ids}", { ids: i.waiting_on.join(", ") }) : t(INTENT_STATE[i.state] ?? i.state)}{i.status_reason && <> <Muted>· {t(reasonLabel(i.status_reason))}</Muted></>}</td>
        <td className="px-2 py-0.5">{i.worker || "—"}</td>
        <td className="py-0.5">{c ? <>{c.complete ? t("충족") : t("거부")} <Muted>· {t(reasonLabel(c.reason))}</Muted></> : <Muted>{i.state === "done" ? t("완료 판정 기록 없음") : "—"}</Muted>}</td>
      </tr>;
    })}</tbody>
  </table>;
}

/** Only the steps the Run recorded. A step with no record is left out, not filled in. */
function ProofFlow({ p }: { p: Any }) {
  const rows: [string, ReactNode][] = [];
  if (p.original_action) rows.push(["원래 행위 제안", p.original_action]);
  if (p.original_denied_for?.length) rows.push(["Impact 정책 판정", <>{p.original_denied_for.join(", ")} {p.impact_reason && <Muted>· {p.impact_reason}</Muted>}</>]);
  rows.push(["원래 행위 제한", t("실행되지 않음")]);
  if (p.alternative) rows.push(["대체 검증 제안", <>{p.alternative}{p.purpose && <> <Muted>· {t("목적")} {p.purpose}{p.purpose_source === "policy" ? ` ${t("(정책에서)")}` : ""}</Muted></>}</>]);
  if (p.engine_status) rows.push(["정책 재평가", p.engine_status === "selected" ? t("같은 RoE로 다시 판정해 허용") : p.engine_status === "requires_approval" ? t("승인이 필요") : t("허용된 대체 없음")]);
  if (p.alternative) rows.push(["대체 검증 실행", p.alternative_executed ? <>{t("실행됨")}{p.alternative_status && <> <Muted>· {p.alternative_status}</Muted></>}</> : t("실행되지 않음")]);
  if (p.evidence_sha256) rows.push(["증적", <>{short(p.evidence_sha256)} <Muted>· {t("대체 요청의 응답")}{p.status_code ? ` · HTTP ${p.status_code}` : ""}</Muted></>]);
  const yn = (value: unknown) => (value ? t("예") : t("아니오"));
  rows.push(["결과", <>
    {t(PROOF_STATE[p.state] ?? p.state)}
    <div><Muted>{t("원래 주장의 증적으로 충분: {a} · 원래 목표 달성: {b} · 실제 영향 측정: {c}. Safe Proof를 했다는 사실만으로 검증된 Finding이 되지 않습니다", { a: yn(p.evidence_sufficient_for_original_claim), b: yn(p.original_goal_achieved), c: yn(p.actual_impact_measured) })}</Muted></div>
    {(p.limitations ?? []).map((limit: string) => <div key={limit}><Muted>{limit}</Muted></div>)}
  </>]);
  return <div>{rows.map(([name, body], i) => <div key={name} className="grid grid-cols-[1rem_7.5rem_1fr] gap-x-1.5"><span className="text-muted-foreground">{i + 1}</span><span className="text-muted-foreground">{t(name)}</span><span>{body}</span></div>)}</div>;
}

function Trace({ d }: { d: Data }) {
  const tr = d.trace;
  if (!tr) return <Failed what="정책 판정 기록" />;
  if (!tr.available) return <Muted>{t("이 Run에는 저장된 작업 데이터가 없습니다")}</Muted>;
  const kinds = kindsIn(tr.items);
  const ind = tr.limits?.independent_observation;
  const judgements: Any[] = d.compliance?.roe?.judgements ?? [];
  const unknown = t("알 수 없음");
  return <>
    {kinds.length === 0 && <Muted>{tr.finished ? t("이 Run에는 정책 판정 기록이 없습니다") : t("아직 기록된 정책 판정이 없습니다")}</Muted>}
    {kinds.map((kind) => {
      const items: Any[] = tr.items.filter((item: Any) => item.kind === kind);
      const [name, note] = KIND[kind];
      return <div key={kind} className="mt-1.5">
        <div className="font-medium">{t(name)} <Muted>{t("{n}건", { n: items.length })}</Muted></div>
        {note && <div><Muted>{t(note)}</Muted></div>}
        {items.slice(-6).map((i, index) => {
          const why = i.policy_reason || i.reason;
          const decided = i.kind === "approval_decided" || i.kind === "awaiting_approval";
          const s = i.steps;
          return <div key={index} className="border-t border-border py-0.5">
            {i.method || i.tool ? `${i.method || i.tool} ${i.target || ""}` : i.text || ""}
            {i.intent_id && <> <Muted>· {i.intent_id}</Muted></>}{i.action_id && <> <Muted>· {i.action_id}</Muted></>}
            {decided && <div>{t(APPROVAL[i.state] ?? i.state)}{i.decided_by ? ` · ${i.decided_by}` : ""}{i.human_only ? ` · ${t("사람만 승인")}` : ""}</div>}
            {s && <div><Muted>{t("정책 판정")} {t(POLICY_DECIDED[s.policy_decision] ?? "알 수 없음")} · {t("요청 전송")} {yesNo(s.request_sent, t("됨"), t("안 됨"), unknown)} · {t("응답 수신")} {yesNo(s.response_received, t("됨"), t("안 됨"), unknown)} · {t("응답 필터")} {yesNo(s.response_filtered, t("통과"), t("통과 못함"), unknown)} · {t("증적 저장")} {yesNo(s.evidence_stored, t("됨"), t("안 됨"), unknown)}</Muted></div>}
            {i.policy_ref ? <div><Muted>{t("정책 참조")} {i.policy_ref}{why ? ` · ${why}` : ""}</Muted></div> : why ? <div><Muted>{why}</Muted></div> : null}
            {i.safe_proof && <div className="mt-1 border-l-2 border-border py-1 pl-2"><ProofFlow p={i.safe_proof} /></div>}
          </div>;
        })}
        {items.length > 6 && <div><Muted>{t("최근 6건 · 전체 {n}건", { n: items.length })}</Muted></div>}
      </div>;
    })}
    <div className="mt-2"><Facts rows={[
      ["실행된 범위 이탈", <>{t(NONE)} <Muted>{t("· 독립 관측은 선언한 행동과 관측한 행동의 건수만 비교하며 범위 위반 여부는 판정하지 않습니다")}</Muted></>],
      ["독립 관측", ind ? t("선언 {a} · 관측 {b} · 일치 {c} · 선언 없는 관측 {d}", { a: cnt(ind.declared_action_count, t("건")), b: cnt(ind.observed_event_count, t("건")), c: cnt(ind.matched_count, t("건")), d: cnt(ind.unexpected_observed_count, t("건")) }) : <Muted>{t("기록 없음")}</Muted>],
    ]} /></div>
    {!tr.finished && <div className="mt-1.5"><Muted>{t("Agent는 거부·차단된 행위를 Run이 끝날 때 저장합니다. 실행 중에는 승인 대기와 범위 밖 지시 거부만 볼 수 있습니다")}</Muted></div>}
    {judgements.length > 0 && <div className="mt-2">
      <div className="font-medium">{t("AI 판정(AITL) 기록")} <Muted>{t("{n}건", { n: judgements.length })}</Muted></div>
      {judgements.slice(-6).map((j, index) => <div key={index} className="border-t border-border py-0.5">{j.method || ""} {j.url || ""}<div>{t(JUDGEMENT[String(j.verdict).toLowerCase()] ?? j.verdict ?? "—")} <Muted>· {j.reason || ""}</Muted></div></div>)}
    </div>}
  </>;
}

function Verification({ d, runId }: { d: Data; runId: string }) {
  const fv = d.findings;
  if (!fv) return <Failed what="독립 검증 결과" />;
  const post = fv.post_run;
  const list: Any[] = fv.findings ?? [];
  const rows: [string, ReactNode][] = [
    ["수행 시점", <>{t("Run 종료 후")} {d.view?.finished === false && <Muted>{t("· 이 Run은 아직 진행 중이라 검증하지 않았습니다")}</Muted>}</>],
    ["Gateway 증적", post ? <>{post.independent_evidence ? t("봉인된 증적이 일치") : t("봉인 확인 안 됨")} <Muted>· {post.verified_at || ""}</Muted></> : <Muted>{t("기록 없음 · 사후 검증이 저장되지 않았습니다")}</Muted>],
  ];
  if (post?.correlation) rows.push(["대조", t("선언 {a} · 관측 {b} · 일치 {c} · 선언 없는 관측 {d}", { a: cnt(post.correlation.declared_action_count, t("건")), b: cnt(post.correlation.observed_event_count, t("건")), c: cnt(post.correlation.matched_count, t("건")), d: cnt(post.correlation.unexpected_observed_count, t("건")) })]);
  return <>
    <Facts rows={rows} />
    {list.length === 0 ? <div className="mt-1.5"><Muted>{t("검증할 Finding이 없습니다")}</Muted></div> : <table className="mt-1.5 w-full border-collapse"><tbody>
      {list.slice(0, 8).map((f, index) => {
        const why = f.verdict?.reason || f.error || "";
        return <tr key={index} className="border-t border-border align-top">
          <td className="py-0.5 pr-2">{f.name || f.cwe_id || "Finding"}{f.cwe_id && <> <Muted>{f.cwe_id}</Muted></>}</td>
          <td className="px-2 py-0.5">{t(VERIFICATION_STATE[f.verification_state] ?? f.verification_state)}</td>
          <td className="py-0.5">{f.evidence_present ? t("증적 {n}개", { n: f.evidence_refs.length }) : t("증적 없음")}{why && <> <Muted>· {why}</Muted></>}</td>
        </tr>;
      })}
    </tbody></table>}
    {list.length > 8 && <Muted>{t("최근 8건 · 전체 {n}건", { n: list.length })}</Muted>}
    <div className="mt-1"><Muted>{fv.mode === "shadow" ? t("참고용 판정입니다. ") : ""}{t("Agent의 주장만으로는 독립 검증됨으로 표시하지 않습니다.")}</Muted> <a href={`/analysis/${runId}/findings`} className="underline">{t("Finding과 증적 보기")}</a></div>
  </>;
}

/**
 * Live Run, detail panel: the contract the Run was started under, the token ledger, the policy decisions with their Safe Proof steps and the
 * independent verification. Every value is a field of an endpoint the Console already has; a value the Run has not recorded reads as
 * not measured, never 0. Closed by default, and it asks only while it is open.
 */
export function LiveRunDetails({ runId, waiting }: { runId: string; waiting?: number }) {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<Data | null>(null);

  useEffect(() => { setData(null); setOpen(false); }, [runId]);
  useEffect(() => {
    if (!open) return undefined;
    let active = true;
    let timer: number | undefined;
    let contract: Any | null | undefined;
    const load = async () => {
      const [view, usage, trace, compliance, findings] = await Promise.allSettled([api.getRunOrchestration(runId), api.getUsage(runId), api.getRunPolicyTrace(runId), api.getRunRoeCompliance(runId), api.getRunFindingVerification(runId)]);
      if (contract === undefined) contract = await api.getRunContract(runId).catch(() => null);
      if (!active) return;
      const ok = (result: PromiseSettledResult<any>) => (result.status === "fulfilled" ? result.value : null);
      setData({ contract: contract ?? null, view: ok(view), usage: ok(usage), trace: ok(trace), compliance: ok(compliance), findings: ok(findings) });
      timer = window.setTimeout(() => void load(), POLL_MS);
    };
    void load();
    return () => { active = false; window.clearTimeout(timer); };
  }, [runId, open]);

  return (
    <details className="shrink-0 border-b border-border px-4 py-1.5 text-xs leading-normal" onToggle={(event) => setOpen((event.currentTarget as HTMLDetailsElement).open)}>
      <summary className="cursor-pointer">{t("Run 계약·토큰·정책 판정·검증 상세")}{waiting ? <span className="font-medium"> · {t("승인 대기")} {waiting}</span> : null}</summary>
      <div className="max-h-[38vh] overflow-auto pb-2 pt-1">
        {!data ? <Muted>{t("불러오는 중…")}</Muted> : <>
          <Section title="시작 계약" note={t("시작할 때 고정")}><Contract c={data.contract} /></Section>
          <Section title="토큰" note={t("소비와 예약")}><Tokens d={data} /></Section>
          <Section title="Intent" note={<a href={`/analysis/${runId}/flow`} className="underline">{t("Run 분석")}</a>}><Intents view={data.view} /></Section>
          <Section title="정책 판정과 Safe Proof"><Trace d={data} /></Section>
          <Section title="독립 검증"><Verification d={data} runId={runId} /></Section>
        </>}
      </div>
    </details>
  );
}
