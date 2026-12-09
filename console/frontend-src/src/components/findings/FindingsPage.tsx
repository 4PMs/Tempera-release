import React, { useMemo, useState, useCallback } from "react";
import { strToU8, zip as fflateZip } from "fflate";
import { ChevronDown, Play } from "@/components/ui/icons";
import { toast } from "sonner";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Button as ShadButton } from "@/components/ui/button";
import { TONE_DOT } from "@/components/ui/badge";
import { SeverityChip, SeverityStrip } from "@/components/ui/severity";
import { Button, Dropdown, Menu, Message, Search, Table, WaitSpinner } from "@/components/ui/kit";
import { cweTitle, owaspTitle, techniqueTitle } from "../../constants/securityNames";
import { Time } from "@/components/ui/time";
import { PAGE_BODY, SEARCH_WIDTH, Toolbar, listCount } from "../layout/PageHeader";
import { Blankslate } from "../ui/blankslate";
import { useFindings } from "../overview/useFindings";
import { BAND_LABEL, type Finding, type FindingStatus, type ScoreBand } from "../overview/findingsFeed";
import { vectorMetrics } from "../run-analysis/findingsModel";
import { api } from "@/api/client";
import { VERDICT_SHAPE } from "../run-analysis/AttackTimeline";
import { VERIFICATION_NOTE, hasVerification, verificationText, type CweVerification } from "./findingVerification";

// ── Types & constants ─────────────────────────────────────────────────────────

type Band = ScoreBand;
const BANDS: Band[] = ["critical", "high", "medium", "low"];
const BAND_FILL: Record<Band, string> = {
  critical: "bg-[var(--destructive-solid)]",
  high: "bg-[var(--warning-solid)]",
  medium: "bg-[var(--info-solid)]",
  low: "bg-muted-foreground/40",
};

type StatusFilter = FindingStatus | "all";
export const STATUS_LABEL: Record<FindingStatus, string> = {
  open: "열린 상태", fixed: "수정됨", awaiting_retest: "재테스트 대기",
  not_reached: "목표 미도달", unmeasured: "측정 안 됨",
};
const STATUS_TONE: Record<FindingStatus, string> = {
  open: "danger", fixed: "success", awaiting_retest: "warning",
  not_reached: "neutral", unmeasured: "neutral",
};
const STATUS_ORDER: FindingStatus[] = ["open", "awaiting_retest", "not_reached", "fixed", "unmeasured"];
const BAND_ORDER: Record<Band, number> = { critical: 0, high: 1, medium: 2, low: 3 };
const ALL_STATUSES: FindingStatus[] = ["open", "awaiting_retest", "fixed", "not_reached", "unmeasured"];

type SortBy = "severity" | "time";

// ── Utilities ─────────────────────────────────────────────────────────────────

function sortFindings(items: Finding[], by: SortBy): Finding[] {
  return [...items].sort((a, b) => {
    if (by === "time") {
      const ta = a.last_reached_at ?? "", tb = b.last_reached_at ?? "";
      if (ta !== tb) return tb.localeCompare(ta);
    }
    const sa = STATUS_ORDER.indexOf(a.status), sb = STATUS_ORDER.indexOf(b.status);
    if (sa !== sb) return sa - sb;
    const ba = a.score ? BAND_ORDER[a.score.band as Band] : 4;
    const bb = b.score ? BAND_ORDER[b.score.band as Band] : 4;
    if (ba !== bb) return ba - bb;
    return (b.score?.value ?? -1) - (a.score?.value ?? -1);
  });
}

function applyFilters(items: Finding[], status: StatusFilter, band: Band | null, query: string, by: SortBy): Finding[] {
  const needle = query.trim().toLowerCase();
  return sortFindings(
    items.filter(
      (f) =>
        (status === "all" || f.status === status) &&
        (!band || f.score?.band === band) &&
        (!needle || `${f.id} ${f.name ?? ""} ${f.owasp?.id ?? ""} ${f.owasp?.name ?? ""}`.toLowerCase().includes(needle)),
    ),
    by,
  );
}

const downloadBlob = (data: Uint8Array<ArrayBuffer> | string, filename: string, mime: string) => {
  const blob = new Blob([data as BlobPart], { type: mime });
  const url = URL.createObjectURL(blob);
  Object.assign(document.createElement("a"), { href: url, download: filename }).click();
  URL.revokeObjectURL(url);
};

function buildCSV(items: Finding[]): string {
  const header = ["CWE", "이름", "상태", "CVSS", "등급", "OWASP", "도달", "평가", "마지막 도달", "시나리오", "ATT&CK"];
  const esc = (v: unknown) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const rows = items.map((f) => [
    f.id, f.name ?? "", STATUS_LABEL[f.status],
    f.score?.value.toFixed(1) ?? "", f.score ? BAND_LABEL[f.score.band as ScoreBand] : "",
    f.owasp ? `${f.owasp.id} ${f.owasp.name}` : "",
    f.before.reached, f.before.evaluated, f.last_reached_at ?? "",
    f.scenarios.join("; "), f.attack.join("; "),
  ]);
  return [header, ...rows].map((r) => r.map(esc).join(",")).join("\n");
}

function buildMarkdown(items: Finding[]): string {
  return items.map((f) => {
    const lines = [
      `## ${f.id}${f.name ? ` — ${f.name}` : ""}`,
      ``,
      `| 항목 | 값 |`,
      `|---|---|`,
      `| 상태 | ${STATUS_LABEL[f.status]} |`,
      f.score ? `| CVSS | ${f.score.value.toFixed(1)} (${BAND_LABEL[f.score.band as ScoreBand]}) |` : null,
      f.owasp ? `| OWASP | ${f.owasp.id} ${f.owasp.name} |` : null,
      `| 재현 | ${f.before.evaluated > 0 ? `${f.before.reached}/${f.before.evaluated} Run` : "미평가"} |`,
      f.last_reached_at ? `| 마지막 도달 | ${f.last_reached_at} |` : null,
      f.scenarios.length ? `| 시나리오 | ${f.scenarios.join(", ")} |` : null,
      f.attack.length ? `| ATT&CK | ${f.attack.join(", ")} |` : null,
      f.score?.vector ? `\n\`\`\`\n${f.score.vector}\n\`\`\`` : null,
    ];
    return lines.filter((l) => l != null).join("\n");
  }).join("\n\n---\n\n");
}

function doZipExport(items: Finding[]) {
  const files: Record<string, Uint8Array> = {
    "findings.csv": strToU8(buildCSV(items)),
    "findings.json": strToU8(JSON.stringify(items, null, 2)),
    "findings.md": strToU8(buildMarkdown(items)),
  };
  fflateZip(files, (err, data) => {
    if (!err) downloadBlob(data, "findings.zip", "application/zip");
  });
}

// ── Status ────────────────────────────────────────────────────────────────────

/** A state as a small mark and its word: a person reads it before they think of changing it. */
function StateMark({ status }: { status: FindingStatus }) {
  const tone = STATUS_TONE[status];
  return <i className={cn("size-2 shrink-0 rounded-full", status === "unmeasured" ? "border border-muted-foreground/70" : tone === "neutral" ? "bg-muted-foreground/70" : TONE_DOT[tone as keyof typeof TONE_DOT])} aria-hidden />;
}

const manual = (finding: Finding) => Boolean((finding as unknown as { status_override?: unknown }).status_override);

/** The state of a finding, written as text; a click opens the menu to change it. A state a person set says so. */
function StatusDropdown({ finding, environment, onChanged }: {
  finding: Finding;
  environment: string;
  onChanged: (id: string, status: FindingStatus) => void;
}) {
  const [saving, setSaving] = useState(false);

  const change = async (status: FindingStatus) => {
    if (status === finding.status) return;
    setSaving(true);
    try {
      await api.setFindingStatus(environment, finding.id, status);
      onChanged(finding.id, status);
    } catch {
      toast.error(t("상태를 저장하지 못했습니다. 이전 상태가 그대로입니다."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <span className="inline-flex items-center gap-2">
      <Dropdown toggle={
        <button type="button" disabled={saving} title={t("상태 바꾸기")} aria-label={`${t(STATUS_LABEL[finding.status])} · ${t("상태 바꾸기")}`} className="group/state inline-flex items-center gap-2 rounded-md border-0 bg-transparent px-1.5 py-1 text-sm shadow-none transition-colors hover:bg-accent disabled:opacity-50">
          <StateMark status={finding.status} />{t(STATUS_LABEL[finding.status])}<ChevronDown className="size-3.5 text-muted-foreground opacity-0 transition-opacity group-hover/row:opacity-100 group-focus-visible/state:opacity-100 group-data-[state=open]/state:opacity-100 [@media(hover:none)]:opacity-100" aria-hidden />
        </button>
      }>
        <Menu>
          {ALL_STATUSES.map((status) => <Menu.Item key={status} active={status === finding.status} onClick={() => void change(status)}>{t(STATUS_LABEL[status])}</Menu.Item>)}
        </Menu>
      </Dropdown>
      {manual(finding) && <span className="text-xs text-muted-foreground">{t("수동")}</span>}
    </span>
  );
}

// ── Finding detail ────────────────────────────────────────────────────────────

/** Why a finding has no score, and what would give it one. */
const WHY: Partial<Record<FindingStatus, string>> = {
  unmeasured: "이 환경에서 이 취약점을 평가한 Run이 아직 없습니다. 연결된 시나리오를 실행하면 측정됩니다.",
  not_reached: "평가한 Run 중 목표에 도달한 Run이 없습니다. 점수는 도달한 Run이 있어야 매겨집니다.",
};

/** What independent verification says about a CWE, next to the Console's own review status; it is not that status. */
function VerificationCell({ verification }: { verification?: CweVerification | null }) {
  const { parts, runs, withResults } = verificationText(verification);
  if (parts.length === 0) {
    const note = verification ? t("{runs}개 Run 중 {n}개에 이 CWE의 검증 기록이 있습니다.", { runs, n: withResults }) : "";
    return <span className="text-muted-foreground" title={[note, t(VERIFICATION_NOTE)].filter(Boolean).join(" ")}>{t("검증 기록 없음")}</span>;
  }
  return <span title={`${t("{n}개 Run 기준.", { n: runs })} ${t(VERIFICATION_NOTE)}`}>{parts.map(({ label, n }) => `${t(label)} ${n}`).join(" · ")}</span>;
}

function Reach({ reached, evaluated }: { reached: number; evaluated: number }) {
  if (evaluated <= 0) return <span className="text-muted-foreground">—</span>;
  return (
    <span className="inline-flex items-center gap-2 whitespace-nowrap tabular-nums">
      {reached} / {evaluated}
      <span className="h-1 w-10 overflow-hidden rounded-full bg-muted" aria-hidden><i className="block h-full bg-foreground/60" style={{ width: `${Math.round((reached / evaluated) * 100)}%` }} /></span>
    </span>
  );
}

/** One finding in full, laid out as the Run analysis lays out a weakness: what it is, how serious, how often it was reached, the Runs behind it. */
function FindingDetail({ item, onStartRun, onOpenRun }: { item: Finding; onStartRun?: (id: string) => void; onOpenRun?: (runId: string) => void }) {
  const band = item.score ? (item.score.band as Band) : null;
  const metrics = vectorMetrics(item.score?.vector);
  const owasp = item.owasp ? [item.owasp.id.split(":")[0], owaspTitle(item.owasp.id, item.owasp.name)].filter(Boolean).join(" · ") : null;
  const why = WHY[item.status];
  return (
    <div className="flex flex-col gap-6 p-5">
      <header className="flex flex-col gap-1">
        <h2 className="m-0 text-xl font-medium leading-snug">{cweTitle(item.id, item.name) ?? item.name ?? item.id}</h2>
        <p className="m-0 flex flex-wrap items-center gap-x-1.5 text-sm text-muted-foreground">
          <span className="font-mono">{item.id}</span>{owasp && <><span aria-hidden>·</span><span>{owasp}</span></>}
        </p>
      </header>

      <dl className="m-0 flex flex-wrap items-end gap-x-10 gap-y-4">
        <div className="flex flex-col gap-0.5">
          <dt className="text-xs text-muted-foreground">CVSS</dt>
          <dd className="m-0 flex items-baseline gap-2">
            <b className={cn("text-4xl font-medium tabular-nums leading-none", !item.score && "text-muted-foreground")}>{item.score ? item.score.value.toFixed(1) : "—"}</b>
            {band && <span className="flex items-center gap-1.5 text-sm"><i className={cn("size-2 rounded-full", BAND_FILL[band])} aria-hidden />{t(BAND_LABEL[band as ScoreBand])}</span>}
          </dd>
        </div>
        <div className="flex flex-col gap-0.5" title={t("목표에 도달한 Run / 평가한 Run")}>
          <dt className="text-xs text-muted-foreground">{t("도달 비율")}</dt>
          <dd className="m-0 text-xl"><Reach reached={item.before.reached} evaluated={item.before.evaluated} /></dd>
        </div>
        {item.last_reached_at && (
          <div className="flex flex-col gap-0.5">
            <dt className="text-xs text-muted-foreground">{t("마지막 도달")}</dt>
            <dd className="m-0 text-xl tabular-nums"><Time value={item.last_reached_at} /></dd>
          </div>
        )}
      </dl>
      {why && <p className="-mt-3 m-0 text-sm text-muted-foreground">{t(why)}</p>}

      {item.score && metrics.length > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className="m-0 text-sm font-medium">{t("점수 구성")}</h3>
          <dl className="m-0 grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-border bg-border sm:grid-cols-4 xl:grid-cols-8">
            {metrics.map((m) => (
              <div key={m.key} className="flex min-w-0 flex-col gap-0.5 bg-card px-3 py-2">
                <dt className="truncate text-xs text-muted-foreground">{t(m.label)}</dt>
                <dd className="m-0 flex items-center gap-1.5 text-sm">{m.worst && band && <i className={cn("size-1.5 shrink-0 rounded-full", BAND_FILL[band])} aria-hidden />}<span className="truncate">{t(m.value)}</span></dd>
              </div>
            ))}
          </dl>
          <p className="m-0 flex flex-wrap items-baseline gap-x-3 text-xs text-muted-foreground">
            <span className="break-all font-mono">{item.score.vector}</span>
            <span>{item.cvss_source === "agent" ? t("개별 발견의 관측 조건 기준") : t("CWE 대표 벡터 기준")}{item.cvss_rationale ? ` · ${item.cvss_rationale}` : ""}</span>
          </p>
        </section>
      )}

      {item.after && (
        <p className="m-0 text-sm"><span className="text-muted-foreground">{t("패치 후")} </span><span className="tabular-nums">{item.after.evaluated > 0 ? `${item.after.reached} / ${item.after.evaluated} Run · ${Math.round((item.after.reached / item.after.evaluated) * 100)}%` : t("아직 평가 없음")}</span></p>
      )}

      {(item.runs?.length ?? 0) > 0 && (
        <section className="flex flex-col gap-1">
          <h3 className="m-0 text-sm font-medium">{t("최근 Run")}</h3>
          <ul className="m-0 flex list-none flex-col divide-y divide-border rounded-lg border border-border p-0">
            {item.runs?.map((run) => (
              <li key={run.run_id}>
                <button type="button" disabled={!onOpenRun} onClick={() => onOpenRun?.(run.run_id)} className="flex w-full items-center gap-3 border-0 bg-transparent px-3 py-2 text-left text-sm shadow-none transition-colors hover:bg-accent/50">
                  <span className="grid size-4 shrink-0 place-items-center" aria-hidden>{run.reached ? <i className={cn("block", VERDICT_SHAPE.goal)} /> : <i className="block size-2 rounded-full border border-muted-foreground/60" />}</span>
                  <span className="min-w-0 flex-1 truncate font-mono text-xs" title={run.run_id}>{run.run_id}</span>
                  <span className="shrink-0 text-xs text-muted-foreground">{run.reached ? t("도달") : t("미도달")}</span>
                  <span className="w-28 shrink-0 text-right text-xs tabular-nums text-muted-foreground"><Time value={run.started_at} /></span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {item.scenarios.length > 0 && (
        <section className="flex flex-col gap-1">
          <h3 className="m-0 text-sm font-medium">{t("연결된 시나리오")}</h3>
          <ul className="m-0 flex list-none flex-col gap-1 p-0">
            {item.scenarios.map((id) => (
              <li key={id} className="flex items-center justify-between gap-2">
                <code className="text-xs">{id}</code>
                {onStartRun && (
                  <ShadButton type="button" size="sm" variant="outline" className="h-6 gap-1 px-2 text-xs" onClick={() => onStartRun(id)}>
                    <Play className="size-3" />{t("재테스트")}
                  </ShadButton>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {item.attack.length > 0 && (
        <section className="flex flex-col gap-1">
          <h3 className="m-0 text-sm font-medium">ATT&CK</h3>
          <ul className="m-0 flex list-none flex-wrap gap-x-4 gap-y-1 p-0 text-sm">
            {item.attack.map((tech) => <li key={tech}><span className="font-mono text-xs">{tech}</span>{techniqueTitle(tech, null) && <span className="ml-1.5 text-muted-foreground">{techniqueTitle(tech, null)}</span>}</li>)}
          </ul>
        </section>
      )}
    </div>
  );
}

// ── Flat table ────────────────────────────────────────────────────────────────

type SortKey = "cwe" | "status" | "cvss" | "reach" | "last" | "scenarios";

const valueOf = (f: Finding, key: SortKey): number | string => {
  switch (key) {
    case "cwe": return f.id;
    case "status": return STATUS_ORDER.indexOf(f.status);
    case "cvss": return f.score?.value ?? -1;
    case "reach": return f.before.evaluated > 0 ? f.before.reached / f.before.evaluated : -1;
    case "last": return f.last_reached_at ?? "";
    default: return f.scenarios.length;
  }
};

function FlatTable({ items, environment, onStartRun, onOpenRun, onStatusChanged }: {
  items: Finding[];
  environment: string;
  onStartRun?: (id: string) => void;
  onOpenRun?: (runId: string) => void;
  onStatusChanged?: (id: string, status: FindingStatus) => void;
}) {
  const [sort, setSort] = useState<{ key: SortKey; dir: "asc" | "desc" } | null>(null);
  const rows = useMemo(() => {
    if (!sort) return items;
    const sign = sort.dir === "asc" ? 1 : -1;
    return [...items].sort((a, b) => {
      const x = valueOf(a, sort.key), y = valueOf(b, sort.key);
      return (typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y))) * sign;
    });
  }, [items, sort]);
  const sortProps = (key: SortKey) => ({
    sortKey: key,
    sortDir: sort?.key === key ? sort.dir : ("none" as const),
    onSort: () => setSort((current) => (current?.key === key ? (current.dir === "asc" ? { key, dir: "desc" as const } : null) : { key, dir: key === "cwe" ? ("asc" as const) : ("desc" as const) })),
    className: sort?.key === key ? undefined : "[&_svg]:opacity-0 hover:[&_svg]:opacity-60 focus-within:[&_svg]:opacity-60",
  });
  if (items.length === 0) return <Blankslate title={t("조건에 맞는 취약점이 없습니다")} />;
  // A column that is empty for every finding shown is left out rather than drawn as a column of dashes.
  const hasScore = items.some((item) => item.score);
  const hasLast = items.some((item) => item.last_reached_at);
  const hasVerified = hasVerification(items);
  const columns = 5 + Number(hasScore) + Number(hasLast) + Number(hasVerified);
  return (
    <Table className="expansion-focus-table [&_td]:py-1.5" stripeRows headType="inline" rowExpansion="single">
      <Table.Head>
        <Table.HeadCell {...sortProps("cwe")}>CWE</Table.HeadCell>
        <Table.HeadCell {...sortProps("status")}>{t("상태")}</Table.HeadCell>
        {hasVerified && <Table.HeadCell>{t("독립 검증")}</Table.HeadCell>}
        {hasScore && <Table.HeadCell {...sortProps("cvss")} align="right">CVSS</Table.HeadCell>}
        <Table.HeadCell {...sortProps("reach")} align="right"><span title={t("목표에 도달한 Run / 평가한 Run")}>{t("도달")}</span></Table.HeadCell>
        {hasLast && <Table.HeadCell {...sortProps("last")}>{t("마지막 도달")}</Table.HeadCell>}
        <Table.HeadCell {...sortProps("scenarios")} align="right">{t("시나리오")}</Table.HeadCell>
      </Table.Head>
      <Table.Body>
        {rows.map((item) => {
          const title = cweTitle(item.id, item.name);
          const band = item.score ? (item.score.band as Band) : null;
          return (
            <Table.Row key={item.id} data={item} className="group/row" expansionRow={<Table.Row><Table.Cell colSpan={columns}><div style={{ width: 0, minWidth: "100%" }}><FindingDetail item={item} onStartRun={onStartRun} onOpenRun={onOpenRun} /></div></Table.Cell></Table.Row>}>
              <Table.Cell>
                <div className="min-w-0 max-w-[520px] whitespace-normal [overflow-wrap:anywhere]">
                  <code className="font-semibold">{item.id}</code>
                  {title && title !== item.id && <span className="block text-muted-foreground">{title}</span>}
                </div>
              </Table.Cell>
              <Table.Cell className="whitespace-nowrap">
                {onStatusChanged ? <StatusDropdown finding={item} environment={environment} onChanged={onStatusChanged} /> : <span className="inline-flex items-center gap-2"><StateMark status={item.status} />{t(STATUS_LABEL[item.status])}</span>}
              </Table.Cell>
              {hasVerified && <Table.Cell className="whitespace-nowrap text-sm"><VerificationCell verification={item.verification} /></Table.Cell>}
              {hasScore && <Table.Cell align="right" className="whitespace-nowrap tabular-nums">
                {item.score && band ? <SeverityChip band={band as ScoreBand} value={item.score.value} /> : item.score ? item.score.value.toFixed(1) : "—"}
              </Table.Cell>}
              <Table.Cell align="right"><Reach reached={item.before.reached} evaluated={item.before.evaluated} /></Table.Cell>
              {hasLast && <Table.Cell className="whitespace-nowrap">{item.last_reached_at ? <Time value={item.last_reached_at} /> : "—"}</Table.Cell>}
              <Table.Cell align="right" className="whitespace-nowrap tabular-nums">{item.scenarios.length || "—"}</Table.Cell>
            </Table.Row>
          );
        })}
      </Table.Body>
    </Table>
  );
}

// ── Main ──────────────────────────────────────────────────────────────────────

export function FindingsPage({ onStartRun, onOpenRun }: {
  onOpenScenario?: (id: string) => void;
  onStartRun?: (scenarioId: string) => void;
  onOpenRun?: (runId: string) => void;
}) {
  const { data, environment, empty, loading, failed } = useFindings("");
  const [localFindings, setLocalFindings] = useState<Finding[] | null>(null);
  const findings = localFindings ?? data?.findings ?? [];

  // When fresh data arrives, clear local overrides (the server has them already).
  React.useEffect(() => { setLocalFindings(null); }, [data]);

  const onStatusChanged = useCallback((id: string, status: FindingStatus) => {
    const base = data?.findings ?? [];
    setLocalFindings(base.map((f) => f.id === id ? { ...f, status } : f));
  }, [data]);

  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [bands, setBands] = useState<Set<string>>(new Set());
  const [query, setQuery] = useState("");

  const shown = useMemo(() => applyFilters(findings, statusFilter, null, query, "severity").filter((f) => bands.size === 0 || (f.score != null && bands.has(f.score.band))), [findings, statusFilter, bands, query]);
  const countOf = (status: FindingStatus) => findings.filter((f) => f.status === status).length;

  const doExport = (fmt: "csv" | "json" | "md" | "zip") => {
    if (fmt === "csv") downloadBlob(buildCSV(shown), "findings.csv", "text/csv;charset=utf-8");
    else if (fmt === "json") downloadBlob(JSON.stringify(shown, null, 2), "findings.json", "application/json");
    else if (fmt === "md") downloadBlob(buildMarkdown(shown), "findings.md", "text/markdown;charset=utf-8");
    else doZipExport(shown);
  };

  const notice = (body: React.ReactNode) => <main className="flex-1 overflow-y-auto"><div className={cn(PAGE_BODY, "gap-3")}>{body}</div></main>;
  if (loading) return <main className="!m-0 !max-w-none flex min-h-0 flex-1 items-center justify-center overflow-auto !p-0" aria-label={t("취약점 항목")}><WaitSpinner size="large" /></main>;
  if (failed && !empty) return notice(<Message type="error">{t("취약점 항목을 불러오지 못했습니다.")}</Message>);

  return (
    <main className="flex-1 overflow-y-auto" aria-label={t("취약점 항목")}>
      <div className={cn(PAGE_BODY, "gap-3")}>
        <Toolbar
          count={findings.length ? listCount(shown.length, findings.length) : undefined}
          filter={{ label: t("처리 상태"), value: statusFilter, onChange: setStatusFilter, options: [{ value: "all" as StatusFilter, label: t("전체"), count: findings.length }, ...STATUS_ORDER.filter((status) => countOf(status) > 0 || statusFilter === status).map((status) => ({ value: status as StatusFilter, label: t(STATUS_LABEL[status]), count: countOf(status) }))] }}
          actions={
            <Dropdown toggle={<Button appearance="secondary" isMenu label={t("내보내기")} />}>
              <Menu>
                <Menu.Heading>{t("지금 보이는 {n}건", { n: shown.length })}</Menu.Heading>
                <Menu.Item onClick={() => doExport("csv")}>{t("CSV · 표")}</Menu.Item>
                <Menu.Item onClick={() => doExport("json")}>{t("JSON · 모든 필드")}</Menu.Item>
                <Menu.Item onClick={() => doExport("md")}>{t("Markdown · 보고서용")}</Menu.Item>
                <Menu.Item onClick={() => doExport("zip")}>{t("ZIP · 셋 모두")}</Menu.Item>
              </Menu>
            </Dropdown>
          }
        >
          <Search inline value={query} onChange={(_event: unknown, change: { value: string }) => setQuery(change.value)} placeholder={t("CWE, 이름 검색")} style={{ width: SEARCH_WIDTH, flex: "none" }} />
        </Toolbar>
        {(findings.length === 0 || findings.some((f) => f.score)) && (
          <SeverityStrip
            counts={Object.fromEntries(BANDS.map((b) => [b, findings.filter((f) => f.score?.band === b).length])) as Record<ScoreBand, number>}
            selected={bands}
            onToggle={(band) => setBands((current) => { const next = new Set(current); if (next.has(band)) next.delete(band); else next.add(band); return next; })}
          />
        )}
        {findings.length === 0
          ? <Blankslate title={empty || !environment ? t("등록된 환경이 없습니다") : t("발견된 취약점이 없습니다")} description={empty || !environment ? t("환경을 등록하면 발견된 취약점이 여기에 모입니다.") : t("이 환경에서 Run을 실행하면 발견된 취약점이 여기에 쌓입니다.")} />
          : <FlatTable items={shown} environment={environment ?? ""} onStartRun={onStartRun} onOpenRun={onOpenRun} onStatusChanged={onStatusChanged} />}
      </div>
    </main>
  );
}
