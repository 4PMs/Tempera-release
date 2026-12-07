import { useEffect, useState, type ReactNode } from "react";
import { t } from "@/i18n";
import { api } from "../../api/client";
import { claimText, CORRELATION, EXPLOIT, IMPACT, INTEGRITY, LEVEL, limits, OBSERVED, PROVENANCE, REACHABILITY, reasonText, ROE, SEVERITY, STATE, STATE_NOTE, word, type Verdict } from "./verificationModel";

type Any = Record<string, any>;
const POLL_MS = 5000;
const Muted = ({ children }: { children: ReactNode }) => <div className="text-xs text-muted-foreground">{children}</div>;
const Th = ({ children }: { children: ReactNode }) => <th className="px-3 py-1.5 text-left text-xs font-medium text-muted-foreground">{children}</th>;

function Detail({ v }: { v: Verdict }) {
  const w = (table: Record<string, string>, value: unknown) => word(table, value, t);
  const rows: [string, string][] = [
    ["증적 무결성", w(INTEGRITY, v.evidence_integrity)], ["증적 출처", w(PROVENANCE, v.evidence_provenance)],
    ["Gateway 대조", w(CORRELATION, v.evidence_correlation)], ["도달성", w(REACHABILITY, v.reachability)],
    ["검증 수준", w(LEVEL, v.verification_level)], ["Safe Proof 적용", v.verification_level === "safe_proof" ? t("적용됨") : t("적용되지 않음")],
    ["시험 영향", w(OBSERVED, v.observed_test_impact)], ["확인된 영향", w(IMPACT, v.impact)],
    ["악용 가능성", w(EXPLOIT, v.exploitability)], ["RoE 준수", w(ROE, v.roe_compliance)],
    ["판정 규칙", v.rule_id ? `${v.rule_id}${v.rule_version ? ` v${v.rule_version}` : ""}` : "—"],
  ];
  return <div className="mt-2 grid grid-cols-[repeat(auto-fill,minmax(210px,1fr))] gap-x-5 gap-y-1.5">{rows.map(([name, value]) => <div key={name}><Muted>{t(name)}</Muted><div>{value}</div></div>)}</div>;
}

function Row({ unique, observations }: { unique: Any; observations: Any[] }) {
  const obs = ((unique.observation_indexes ?? []) as number[]).map((i) => observations[i]).filter(Boolean);
  const shown = obs.find((o) => o.verification_state === unique.verification_state) ?? obs[0] ?? {};
  const v: Verdict | null = shown.verdict ?? null;
  const reasons = [...new Set(obs.flatMap((o) => (o.verdict?.reasons ?? []) as string[]))];
  const err = obs.map((o) => o.error).filter(Boolean)[0];
  const state = unique.verification_state;
  const cwe = (unique.cwe_ids ?? []).join(", ");
  const cell = "border-t border-border px-3 pb-1 pt-2 align-top";
  return <>
    <tr>
      <td className={cell}>
        <div className="font-medium">{unique.name}</div>
        <Muted>{t("Agent 보고")} · {t("심각도")} {word(SEVERITY, unique.severity, t)}{cwe ? ` · ${cwe}` : ""}{unique.observation_count > 1 ? ` · ${t("관측 {n}회", { n: unique.observation_count })}` : ""}</Muted>
        {unique.claim && <Muted>{t("주장")}: {claimText(unique.claim)}</Muted>}
      </td>
      <td className={cell}>
        <span aria-hidden className={`mr-1.5 inline-block size-2 rounded-full border-[1.5px] border-foreground ${state === "verified" ? "bg-foreground" : ""}`} />{word(STATE, state, t)}
        <Muted>{STATE_NOTE[state] ? t(STATE_NOTE[state]) : ""}</Muted>
      </td>
      <td className={cell}>
        {v ? word(PROVENANCE, v.evidence_provenance, t) : shown.evidence_present ? t("Agent 기록뿐") : t("증적 없음")}
        <Muted>{v ? `${t("무결성")} ${word(INTEGRITY, v.evidence_integrity, t)}` : t("증적 참조 {n}건", { n: (unique.evidence_refs ?? []).length })}</Muted>
      </td>
      <td className={cell}>{reasons.length ? reasons.map((r) => <div key={r}>{reasonText(r, t)}</div>) : err ? t("검증 오류: {err}", { err }) : t("기록된 근거 없음")}</td>
    </tr>
    <tr><td colSpan={4} className="px-3 pb-2">
      <details><summary className="cursor-pointer text-xs text-muted-foreground">{t("검증 상세와 한계")}</summary>
        {v && <Detail v={v} />}
        <ul className="m-0 mt-2 pl-[18px] text-xs text-muted-foreground">{limits(v, t).map((line) => <li key={line}>{line}</li>)}</ul>
      </details>
    </td></tr>
  </>;
}

/** Under a Run's findings: what the Agent reported next to what the Gateway's own record shows. The Console's own "confirmed" is a different thing and stays where it is. */
export function FindingVerificationPanel({ runId }: { runId: string }) {
  const [data, setData] = useState<Any | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  useEffect(() => {
    setData(null); setFailed(null);
    let active = true;
    let timer: number | undefined;
    const load = async () => {
      try {
        const next = await api.getRunFindingVerification(runId);
        if (active) { setData(next); setFailed(null); }
      } catch (error) {
        if (active) setFailed(error instanceof Error && error.message ? error.message : t("검증 결과를 불러오지 못했습니다."));
      }
      if (active) timer = window.setTimeout(() => void load(), POLL_MS);
    };
    void load();
    return () => { active = false; window.clearTimeout(timer); };
  }, [runId]);

  const shell = "mx-6 mb-6 mt-4 max-w-[1392px] rounded-lg border border-border bg-card";
  if (failed && !data) return <section className={`${shell} px-4 py-3`}><h3 className="m-0 text-sm font-medium">{t("독립 검증")}</h3><p className="m-0 mt-1.5 text-[13px] text-muted-foreground">{t("검증 결과를 불러오지 못했습니다. 이 Run의 발견은 독립 증적으로 확인되지 않은 상태로 보세요.")}</p></section>;
  if (!data) return null;
  const uniques: Any[] = data.unique_findings ?? [];
  const post = data.post_run;
  const gateway = post
    ? `${t("Gateway 증적")} ${post.independent_evidence ? t("봉인 확인됨") : t("봉인을 확인하지 못함")}${post.correlation?.declared_action_count != null ? ` · ${t("Agent가 선언한 요청 {a}건 중 {b}건이 Gateway 기록과 일치", { a: post.correlation.declared_action_count, b: post.correlation.matched_count ?? 0 })}` : ""}`
    : t("Run 종료 후 Gateway 대조 결과 없음");
  const counts = data.counts?.by_state ?? {};
  const summary = uniques.length ? Object.keys(STATE).filter((s) => counts[s]).map((s) => `${t(STATE[s])} ${counts[s]}`).join(" · ") : "";
  return (
    <section className={shell}>
      <div className="px-4 pb-1 pt-3">
        <h3 className="m-0 text-sm font-medium">{t("독립 검증")}</h3>
        <p className="m-0 mt-1 text-xs text-muted-foreground">{gateway}{summary ? ` · ${summary}` : ""}</p>
        <p className="m-0 mt-0.5 text-xs text-muted-foreground">{t("위의 \"확정\"은 Agent의 보고를 검토에서 수락했다는 뜻이고, 이 표의 독립 검증과는 별개입니다. 검증 결과는 참고용이며 확정을 대신하지 않습니다.")}</p>
      </div>
      {uniques.length ? (
        <table className="w-full border-collapse text-[13px]">
          <thead><tr><Th>{t("발견 (Agent 보고)")}</Th><Th>{t("검증 상태")}</Th><Th>{t("증적")}</Th><Th>{t("판정 근거")}</Th></tr></thead>
          <tbody>{uniques.map((u) => <Row key={u.key} unique={u} observations={data.findings ?? []} />)}</tbody>
        </table>
      ) : <p className="m-0 p-3 text-[13px] text-muted-foreground">{data.mode ? t("검증 결과에 기록된 Finding이 없습니다.") : t("이 Run에서는 Finding 검증이 실행되지 않았습니다.")} {t("위 발견은 Agent의 보고이며 독립 증적으로 확인된 것이 아닙니다.")}</p>}
    </section>
  );
}
