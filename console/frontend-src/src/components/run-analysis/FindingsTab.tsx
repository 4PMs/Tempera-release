import { useEffect, useMemo, useState } from "react";
import { Message, Search as KitSearch } from "@/components/ui/kit";
import { FacetSelect } from "@/components/ui/facet-select";
import { ArrowUpRight, ExternalLink } from "@/components/ui/icons";
import { t } from "@/i18n";
import { api } from "../../api/client";
import type { NormalizedFinding, RunFindingsResponse } from "../../api/client";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Segmented } from "@/components/ui/segmented";
import { CallLine } from "../analysis/analysisUi";
import type { StepRow } from "../analysis/analysisModel";
import type { RunWeaknesses } from "../analysis/useRunAnalysis";
import { BAND_LABEL } from "../overview/findingsFeed";
import type { ScoreBand } from "../overview/findingsFeed";
import { cweTitle, owaspTitle, techniqueTitle } from "../../constants/securityNames";
import { bandTally, filterWeaknesses, vectorMetrics, type Band, type StateFilter, type Weakness } from "./findingsModel";
import { offsetLabel } from "./killChainModel";
import { VERDICT_SHAPE } from "./AttackTimeline";
import { stepNo } from "../../utils/stepNo";

/** The band's colour, the one the alerts and the home use for severity, so a score reads the same here. */
const BAND_FILL: Record<Band, string> = { critical: "bg-[var(--destructive-solid)]", high: "bg-[var(--warning-solid)]", medium: "bg-[var(--info-solid)]", low: "bg-muted-foreground/40" };
/** Where the Run stands on a weakness. Process state, so it carries no colour of its own. */
const STATE_WORD: Record<string, string> = { confirmed: "평가 승인됨", candidate: "사람 검토 대기", rejected: "평가 반려됨", not_reached: "목표 미도달", unmeasured: "측정 안 됨" };

const BANDS: Band[] = ["critical", "high", "medium", "low"];
const bandOf = (item: Weakness): Band | null => (item.score ? (item.score.band as Band) : null);
const owaspLine = (item: Weakness) => (item.owasp ? [item.owasp.id.split(":")[0], owaspTitle(item.owasp.id, item.owasp.name)].filter(Boolean).join(" · ") : null);

const Pre = ({ children }: { children: string }) => <pre className="m-0 max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-md border border-border bg-muted/40 p-3 font-mono text-xs">{children}</pre>;
const Heading = ({ children }: { children: React.ReactNode }) => <h3 className="m-0 text-sm font-medium">{children}</h3>;

/** The state of a weakness as a shape: the diamond the goal has everywhere is a proven one, an outlined diamond waits for a person, a hollow circle was not reached. */
function StateMark({ state }: { state: string }) {
  return (
    <span className="grid size-4 shrink-0 place-items-center" aria-hidden>
      {state === "confirmed" ? <i className={cn("block", VERDICT_SHAPE.goal)} /> : state === "candidate" ? <i className="block size-2.5 rotate-45 border border-foreground" /> : <i className="block size-2 rounded-full border border-muted-foreground/60" />}
    </span>
  );
}

/** The groups of the list: what the Run proved, what waits for a person, and the rest. */
const GROUPS: { id: string; label: string; has: (state: string) => boolean }[] = [
  { id: "proven", label: "Agent 보고 수락됨", has: (state) => state === "confirmed" },
  { id: "waiting", label: "사람 검토 대기", has: (state) => state === "candidate" },
  { id: "rest", label: "도달하지 못함", has: (state) => state !== "confirmed" && state !== "candidate" },
];

/** One weakness in the list beside the detail: its state, the id, the Korean name, the score. Only a proven one carries the colour of its band, an unreached one's score is a reference. */
function ListItem({ item, current, onPick }: { item: Weakness; current: boolean; onPick: () => void }) {
  const band = bandOf(item);
  const proven = item.state === "confirmed";
  return (
    <button type="button" aria-pressed={current} onClick={onPick} className={cn("relative flex w-full shrink-0 items-stretch gap-2.5 overflow-hidden rounded-lg border-0 bg-transparent p-0 text-left shadow-none transition-colors hover:bg-accent/50", current && "bg-accent")}>
      <span className={cn("w-1 shrink-0", proven && band ? BAND_FILL[band] : "bg-transparent")} aria-hidden />
      <span className="flex min-w-0 flex-1 items-start gap-2 py-2">
        <span className="mt-0.5"><StateMark state={item.state} /></span>
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <code className="text-xs text-muted-foreground">{item.id}</code>
          <span className={cn("line-clamp-2 text-sm", !proven && "text-muted-foreground")}>{cweTitle(item.id, item.name) ?? item.name ?? item.id}</span>
        </span>
      </span>
      <b className={cn("shrink-0 self-center pr-3 text-base tabular-nums", proven ? "font-medium" : "font-normal text-muted-foreground")}>{item.score ? item.score.value.toFixed(1) : "—"}</b>
    </button>
  );
}

/** The CVSS vector as eight cells, each a metric and its value in words. A value that raises the risk carries a dot in the band's colour. */
function VectorStrip({ item }: { item: Weakness }) {
  const band = item.state === "confirmed" || item.state === "candidate" ? bandOf(item) : null;
  const metrics = vectorMetrics(item.score?.vector ?? item.cvss);
  if (metrics.length === 0) return null;
  return (
    <div className="flex flex-col gap-2">
      <dl className="m-0 grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-border bg-border sm:grid-cols-4 xl:grid-cols-8">
        {metrics.map((metric) => (
          <div key={metric.key} className="flex min-w-0 flex-col gap-0.5 bg-card px-3 py-2">
            <dt className="truncate text-xs text-muted-foreground">{t(metric.label)}</dt>
            <dd className="m-0 flex items-center gap-1.5 text-sm">
              {metric.worst && <i className={cn("size-1.5 shrink-0 rounded-full", band ? BAND_FILL[band] : "bg-muted-foreground/40")} aria-hidden />}
              <span className="truncate">{t(metric.value)}</span>
            </dd>
          </div>
        ))}
      </dl>
      <p className="m-0 flex flex-wrap items-baseline gap-x-3 text-xs text-muted-foreground">
        <span className="break-all font-mono">{item.score?.vector ?? item.cvss}</span>
        <span className="inline-flex items-center gap-1.5"><i className="size-1.5 rounded-full bg-muted-foreground/60" aria-hidden />{t("위험을 높이는 값")}</span>
        <span>{item.cvss_source === "agent" ? t("개별 발견의 관측 조건 기준") : t("CWE 대표 벡터 기준")}{item.cvss_rationale ? ` · ${item.cvss_rationale}` : ""}</span>
      </p>
    </div>
  );
}

/** The request and the response of the step that proved the weakness, one at a time. */
function Evidence({ proof, onOpenStep }: { proof: StepRow; onOpenStep: (seq: number) => void }) {
  const [view, setView] = useState<"request" | "response">("request");
  const body = view === "request" ? proof.request : proof.response;
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Segmented size="sm" label={t("증거")} value={view} onChange={setView} options={[{ value: "request", label: t("요청") }, { value: "response", label: t("응답") }]} />
        <Button type="button" variant="ghost" size="sm" className="h-7 gap-1 px-2 text-xs text-primary" onClick={() => onOpenStep(proof.seq)}>{t("이 단계 열기")}<ArrowUpRight className="size-3" aria-hidden /></Button>
      </div>
      <CallLine step={proof} wrap className="text-xs" />
      {body ? <Pre>{body}</Pre> : <p className="m-0 text-sm text-muted-foreground">{view === "request" ? t("요청 내용이 기록되지 않았습니다") : t("응답 내용이 기록되지 않았습니다")}</p>}
    </div>
  );
}

/** What the Run found out about this weakness, in one line. */
const CONCLUSION: Record<string, string> = {
  confirmed: "Agent 보고 수락됨",
  candidate: "Agent 보고, 사람 검토 대기",
  rejected: "검토에서 반려됐습니다",
  not_reached: "이 Run은 여기까지 도달하지 못했습니다",
  unmeasured: "이 Run에서는 측정하지 않았습니다",
};

/** One weakness as a page of a report: whether the Run proved it, what it is, how serious, how it was proved, what to do about it. */
function Detail({ item, normalized, rows, onOpenStep, onReview, reviewing }: { item: Weakness; normalized?: NormalizedFinding; rows: StepRow[]; onOpenStep: (seq: number) => void; onReview: (status: "accepted" | "rejected") => void; reviewing: boolean }) {
  const band = bandOf(item);
  const reached = item.state === "confirmed" || item.state === "candidate";
  const proof = reached && item.step != null ? rows.find((row) => row.seq === item.step) : undefined;
  const start = rows.find((row) => row.time != null)?.time;
  const at = proof ? offsetLabel(proof.time, start) : null;
  const technique = proof?.technique;
  const owasp = owaspLine(item);
  return (
    <article className="flex min-w-0 flex-col gap-6 p-5 md:p-6">
      <header className="flex flex-col gap-2">
        <h2 className="m-0 text-xl font-medium leading-snug">{cweTitle(item.id, item.name) ?? item.name ?? item.id}</h2>
        <p className="m-0 flex flex-wrap items-center gap-x-1.5 text-sm text-muted-foreground">
          {[
            <span key="id" className="font-mono">{item.id}</span>,
            owasp ? <span key="owasp">{owasp}</span> : null,
            item.url ? <a key="url" href={item.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-0.5 text-primary hover:underline">MITRE<ExternalLink className="size-3" aria-hidden /></a> : null,
          ].filter(Boolean).flatMap((node, index) => (index === 0 ? [node] : [<span key={`dot-${index}`} aria-hidden>·</span>, node]))}
        </p>
        <p className="m-0 flex flex-wrap items-center gap-x-2 text-sm font-medium">
          <StateMark state={item.state} />
          {t(CONCLUSION[item.state] ?? item.state)}
          {item.step != null && reached && <span className="font-normal text-muted-foreground tabular-nums">· #{stepNo(item.step)}{at ? ` · ${at}` : ""}</span>}
          {item.state === "confirmed" && !proof && <span className="font-normal text-muted-foreground">· {t("근거가 된 실행 단계가 연결되지 않았습니다")}</span>}
        </p>
        {normalized && <p className="m-0 flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground">
          <span>{t("검증 상태")}: {normalized.verification_state}</span>
          {normalized.claim_validity && <span>{t("주장 타당성")}: {normalized.claim_validity}</span>}
          {normalized.reachability && <span>{t("도달 가능성")}: {normalized.reachability}</span>}
          {normalized.independent_verification && <span>{t("독립 검증")}</span>}
          {normalized.evidence_refs.length > 0 && <span>{t("증적 참조")}: {normalized.evidence_refs.length}</span>}
        </p>}
      </header>

      <dl className="m-0 flex flex-wrap items-end gap-x-10 gap-y-4">
        <div className="flex flex-col gap-0.5">
          <dt className="text-xs text-muted-foreground">{reached ? "CVSS" : t("참고 점수")}</dt>
          <dd className="m-0 flex items-baseline gap-2">
            <b className={cn("text-4xl font-medium tabular-nums leading-none", (!item.score || !reached) && "text-muted-foreground")}>{item.score ? item.score.value.toFixed(1) : "—"}</b>
            {band && <span className="flex items-center gap-1.5 text-sm">{reached && <i className={cn("size-2 rounded-full", BAND_FILL[band])} aria-hidden />}{t(BAND_LABEL[band as ScoreBand])}</span>}
          </dd>
        </div>
        {reached && (
          <div className="flex flex-col gap-0.5" title={t("이 Run에서 같은 방법이 통한 비율")}>
            <dt className="text-xs text-muted-foreground">{t("재현율")}</dt>
            <dd className="m-0 text-xl tabular-nums">{item.score ? `${Math.round(item.score.reproducibility * 100)}%` : "—"}</dd>
          </div>
        )}
        {technique && (
          <div className="flex min-w-0 flex-col gap-0.5">
            <dt className="text-xs text-muted-foreground">ATT&CK</dt>
            <dd className="m-0 text-sm"><span className="font-mono">{technique.id}</span>{techniqueTitle(technique.id, technique.name) && <span className="ml-2 text-muted-foreground">{techniqueTitle(technique.id, technique.name)}</span>}</dd>
          </div>
        )}
      </dl>
      {!reached && item.score && <p className="-mt-3 m-0 text-xs text-muted-foreground">{t("CWE 대표 벡터로 계산한 참고값입니다. 이 Run이 확인한 점수가 아닙니다.")}</p>}

      {item.score ? (
        <section className="flex flex-col gap-2"><Heading>{t("점수 구성")}</Heading><VectorStrip item={item} /></section>
      ) : item.cvss_source === "agent" ? (
        <section className="flex flex-col gap-2">
          <Heading>{t("검토 전 제안")}</Heading>
          <p className="m-0 break-all font-mono text-xs">{item.cvss || t("미평가")}</p>
          <p className="m-0 text-sm text-muted-foreground">{item.cvss_rationale || t("점수 산정 근거가 없습니다.")}</p>
        </section>
      ) : null}

      {proof && (
        <section className="flex flex-col gap-2">
          <Heading>{t("증거")}</Heading>
          <Evidence proof={proof} onOpenStep={onOpenStep} />
        </section>
      )}

      {(item.mitigation?.length ?? 0) > 0 && (
        <section className="flex flex-col gap-2">
          <Heading>{t("조치 방법")}</Heading>
          <ol className="m-0 grid gap-1.5 pl-5 text-sm">{item.mitigation?.map((step) => <li key={step}>{step}</li>)}</ol>
        </section>
      )}

      {item.state === "candidate" && (
        <div className="flex flex-wrap items-center gap-2 border-t border-border pt-4 text-sm">
          <span className="mr-auto text-muted-foreground">{t("사람 검토 대기")}</span>
          <Button type="button" size="sm" variant="outline" disabled={reviewing} onClick={() => onReview("rejected")}>{t("반려")}</Button>
          <Button type="button" size="sm" disabled={reviewing} onClick={() => onReview("accepted")}>{t("평가 승인")}</Button>
        </div>
      )}
    </article>
  );
}

/**
 * Findings: the weaknesses (CWE) this Run's scenario tests, each laid out as a page of a report. With two or more, a narrow list sits at the
 * left and the chosen one fills the rest; with one, it is the page. The detail is always open: what it is, how serious, how the Run proved it
 * with the very request and response, and the usual fix.
 */
export function FindingsTab({ runId, weaknesses, normalizedFindings, rows, onOpenStep }: { runId: string; weaknesses?: RunWeaknesses; normalizedFindings?: RunFindingsResponse; rows: StepRow[]; onOpenStep: (seq: number) => void }) {
  const [localWeaknesses, setLocalWeaknesses] = useState(weaknesses);
  const [reviewing, setReviewing] = useState(false);
  const [reviewError, setReviewError] = useState("");
  const [picked, setPicked] = useState<string | null>(null);
  useEffect(() => setLocalWeaknesses(weaknesses), [weaknesses]);
  const all = useMemo(() => localWeaknesses?.weaknesses ?? [], [localWeaknesses]);
  const [state, setState] = useState<StateFilter>("all");
  const [bands, setBands] = useState<Set<Band>>(new Set());
  const [query, setQuery] = useState("");
  const tally = useMemo(() => bandTally(all), [all]);
  const items = useMemo(() => filterWeaknesses(all, state, bands, query), [all, state, bands, query]);
  const review = async (cweId: string, status: "accepted" | "rejected") => {
    setReviewing(true);
    setReviewError("");
    try { setLocalWeaknesses(await api.reviewWeakness(runId, cweId, { status }) as RunWeaknesses); }
    catch (error) { setReviewError(error instanceof Error ? error.message : t("검토 상태를 저장하지 못했습니다.")); }
    finally { setReviewing(false); }
  };

  const empty = all.length === 0;
  const proven = all.filter((item) => item.state === "confirmed").length;
  const current = items.find((item) => item.id === picked) ?? items[0];
  const normalized = normalizedFindings?.items.find((finding) => finding.id === current?.id);
  const detail = !current ? <p className="m-0 p-6 text-sm text-muted-foreground">{t("조건에 맞는 취약점이 없습니다.")}</p> : <Detail key={current.id} item={current} normalized={normalized} rows={rows} onOpenStep={onOpenStep} reviewing={reviewing} onReview={(status) => void review(current.id, status)} />;
  // With nothing mapped or nothing reported the page still stands: its filters, its empty list and the reason in place of the detail.
  const emptyDetail = (
    <div className="flex flex-col gap-2 p-5 md:p-6">
      <h2 className="m-0 text-base font-medium">{t("이 시나리오에 매핑된 취약점이 없습니다.")}</h2>
      <p className="m-0 max-w-[70ch] text-sm text-muted-foreground">
        {weaknesses === undefined
          ? t("취약점 정보를 불러오지 못했습니다. 잠시 후 새로고침해 주세요.")
          : weaknesses.mapped === false
            ? t("이 Run의 시나리오에는 취약점(CWE)이 매핑되어 있지 않습니다. 매핑이 없으면 '취약점 없음'이 아니라 측정되지 않은 상태입니다. 시나리오에 취약점을 매핑하면 다음 Run부터 여기에 표시됩니다.")
            : t("이 Run에서는 Agent가 보고한 취약점이 없습니다. 취약점이 보고되면 목록과 근거가 여기에 표시됩니다.")}
      </p>
    </div>
  );
  return (
    <div className="mx-auto flex w-full max-w-[1440px] flex-col gap-3 p-4 md:p-6">
      {reviewError && <Message type="error">{reviewError}</Message>}
      {all.length === 1 && current ? (
        <div className="rounded-lg border border-border bg-card">{detail}</div>
      ) : (
        <div className="grid items-start gap-4 lg:grid-cols-[280px_minmax(0,1fr)]">
          <nav aria-label={t("취약점 항목")} className="flex flex-col gap-2 rounded-lg border border-border bg-card p-2 lg:sticky lg:top-4 lg:max-h-[calc(100vh-6rem)]">
            <KitSearch inline className="shrink-0" disabled={empty} value={query} onChange={(_event: unknown, change: { value: string }) => setQuery(change.value)} placeholder={t("CWE, 이름 검색")} style={{ width: "100%" }} />
            <Segmented size="sm" className="shrink-0" label={t("상태")} value={state} onChange={setState} options={[{ value: "all", label: t("전체"), count: all.length }, { value: "confirmed", label: t("목표 도달"), count: proven }, { value: "not_reached", label: t("목표 미도달"), count: all.length - proven }]} />
            <FacetSelect label={t("심각도")} options={BANDS.map((band) => ({ value: band, label: t(BAND_LABEL[band as ScoreBand]), count: tally[band] }))} selected={bands as Set<string>} onChange={(next) => setBands(next as Set<Band>)} />
            <div className="flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto">
              {empty && <p className="m-0 px-3 py-2 text-xs text-muted-foreground">{t("나열할 취약점이 없습니다.")}</p>}
              {GROUPS.map((group) => {
                const mine = items.filter((item) => group.has(item.state));
                if (mine.length === 0) return null;
                return (
                  <div key={group.id} className="flex flex-col gap-1">
                    <p className="m-0 px-3 pb-0.5 pt-2 text-xs text-muted-foreground">{t(group.label)} <span className="tabular-nums">{mine.length}</span></p>
                    {mine.map((item) => <ListItem key={item.id} item={item} current={item.id === current?.id} onPick={() => setPicked(item.id)} />)}
                  </div>
                );
              })}
            </div>
          </nav>
          <div className="rounded-lg border border-border bg-card">{empty ? emptyDetail : detail}</div>
        </div>
      )}
    </div>
  );
}
