import { useMemo, useRef, useState } from "react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Button, Search, Table } from "@/components/ui/kit";
import { FacetSelect } from "@/components/ui/facet-select";
import { RefreshCw, Upload } from "lucide-react";
import { Switch } from "@/components/ui/shadcn/switch";
import { periodText, shortTime } from "./format";
import { groupKeyOf, statusWord, type Policy, type RoeRecord } from "./model";

type State = "approved" | "open" | "retired";
const STATE_OF = (item: RoeRecord): State => (item.status === "approved" ? "approved" : item.status === "retired" ? "retired" : "open");
const STATE_WORD: Record<State, string> = { approved: "승인", open: "초안·검토", retired: "폐기" };
type SortKey = "state" | "name" | "env" | "version" | "targets" | "period" | "modified";

/** An approved RoE whose period is over, or has not begun, is not in force; the row says so in words. */
const phaseOf = (item: RoeRecord, now = Date.now()): "live" | "expired" | "upcoming" => {
  if (item.status !== "approved") return "live";
  const until = item.valid_until ? new Date(item.valid_until).getTime() : NaN;
  const from = item.valid_from ? new Date(item.valid_from).getTime() : NaN;
  return !Number.isNaN(until) && until < now ? "expired" : !Number.isNaN(from) && from > now ? "upcoming" : "live";
};
const stateWord = (item: RoeRecord) => { const phase = phaseOf(item); return phase === "expired" ? "만료" : phase === "upcoming" ? "시작 전" : statusWord(item); };
/** A RoE that can be switched on or off; the rest keep the same indent so the words line up. */
const hasSwitch = (item: RoeRecord) => item.status === "approved" || item.status === "retired";

/** A RoE's state: the switch that turns it on or off (the server refuses to start a Run on one that is off), then the word for what stage it is in. */
function StateMark({ item, indent, busy, onToggle }: { item: RoeRecord; indent: boolean; busy: boolean; onToggle: (item: RoeRecord, active: boolean) => void }) {
  const muted = !(item.status === "approved" && phaseOf(item) === "live");
  const on = item.active !== false;
  return (
    <span className={cn("inline-flex items-center gap-2 whitespace-nowrap", muted && "text-muted-foreground", indent && !hasSwitch(item) && "pl-10")}>
      {hasSwitch(item) && <span onClick={(event) => event.stopPropagation()} className="inline-flex"><Switch checked={on} disabled={busy} onCheckedChange={(value) => onToggle(item, value)} aria-label={t("{name} 활성화", { name: item.label })} title={on ? t("켜짐: 이 RoE로 Run을 시작할 수 있습니다") : t("꺼짐: 이 RoE로는 Run을 시작할 수 없습니다")} /></span>}
      {t(stateWord(item))}
      {hasSwitch(item) && !on && <span className="text-xs">{t("꺼짐")}</span>}
    </span>
  );
}

/** What a RoE limits, in the terms the editor uses: how many of the three impact categories are blocked and how many need approval. A RoE nobody has edited the limits of has only the defaults. */
function impactText(policy: Policy): string {
  const raw = (policy as unknown as { impact_policy?: Record<string, unknown> | null }).impact_policy;
  if (!raw) return "기본값";
  const defaults: Record<string, string> = { data_integrity: "deny", business_side_effects: "require_approval", sensitive_data: "require_approval" };
  const decisions = Object.keys(defaults).map((key) => { const value = raw[key]; const decision = typeof value === "string" ? value : value && typeof value === "object" ? (value as { decision?: string }).decision : undefined; return decision === "allow" || decision === "deny" || decision === "require_approval" ? decision : defaults[key]; });
  const deny = decisions.filter((value) => value === "deny").length;
  const approval = decisions.filter((value) => value === "require_approval").length;
  return [deny ? t("차단 {n}", { n: deny }) : "", approval ? t("승인 필요 {n}", { n: approval }) : ""].filter(Boolean).join(" · ") || t("제한 없음");
}

/** A time the way the list writes it; the year is added only when it is not this year. */
const stamp = (value?: string | null) => { const text = shortTime(value); if (text === "—" || !value) return text; const year = new Date(value).getFullYear(); return year === new Date().getFullYear() ? text : `${String(year).slice(2)}-${text}`; };

/** What a RoE goes through before it is enforced, as the editor has it: written, tried against requests, then reviewed and approved. */

/**
 * The RoEs, one row each (its newest version), laid out as the other analysis lists are: search and filter on the left, the one action on
 * the right, a table with sortable headers whose row opens the RoE. With none, the page is what a RoE goes through and the ways to begin.
 */
export function RoeList({ items, policyOf, loadError, onOpen, onDuplicate, onRefresh, onToggle, onBlank, onUpload, onTemplates }: {
  items: RoeRecord[]; policyOf: (item: RoeRecord) => Policy; loadError: boolean;
  onOpen: (item: RoeRecord) => void; onDuplicate: (item: RoeRecord) => void; onRefresh: () => void; /** Switches a RoE on or off. */ onToggle: (item: RoeRecord, active: boolean) => Promise<void>;
  /** An empty RoE to fill in. */ onBlank: () => void; /** A RoE that starts from a policy document, read at once. */ onUpload: (file?: File) => void; /** Opens the templates page. */ onTemplates: () => void;
}) {
  const pick = useRef<HTMLInputElement>(null);
  const picker = <input ref={pick} type="file" className="hidden" accept=".pdf,.docx,.xlsx,.csv,.txt,.md,.json,.yaml,.yml" onChange={(event) => { onUpload(event.target.files?.[0]); event.target.value = ""; }} />;
  const [switching, setSwitching] = useState<number | null>(null);
  const toggle = async (item: RoeRecord, active: boolean) => { setSwitching(item.id); try { await onToggle(item, active); } finally { setSwitching(null); } };
  const [query, setQuery] = useState("");
  const [states, setStates] = useState<Set<string>>(new Set());
  const [sort, setSort] = useState<{ key: SortKey; dir: "asc" | "desc" } | null>(null);
  const rows = useMemo(() => {
    const groups = new Map<string, RoeRecord[]>();
    for (const item of items) groups.set(groupKeyOf(item), [...(groups.get(groupKeyOf(item)) ?? []), item]);
    return [...groups.entries()].map(([key, versions]) => {
      const sorted = [...versions].sort((a, b) => b.version - a.version);
      return { key, latest: sorted[0], count: sorted.length, policy: policyOf(sorted[0]) };
    });
  }, [items, policyOf]);
  const q = query.trim().toLowerCase();
  const kept = rows.filter((row) => (states.size === 0 || states.has(STATE_OF(row.latest))) && (!q || `${row.latest.label} ${row.latest.environment_id} ${row.latest.company_id} ${row.latest.engagement_id}`.toLowerCase().includes(q)));
  const shown = useMemo(() => {
    if (!sort) return kept;
    const value = (row: (typeof kept)[number]): string | number => {
      switch (sort.key) {
        case "state": return STATE_OF(row.latest);
        case "name": return row.latest.label.toLowerCase();
        case "env": return row.latest.environment_id ?? "";
        case "version": return row.latest.version;
        case "targets": return row.policy.scope_rules.filter((rule) => rule.value.trim()).length;
        case "period": return row.latest.valid_until ?? "";
        default: return row.latest.updated_at ?? row.latest.created_at ?? "";
      }
    };
    return [...kept].sort((a, b) => { const x = value(a); const y = value(b); const order = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y)); return sort.dir === "asc" ? order : -order; });
  }, [kept, sort]);
  const sortProps = (key: SortKey) => ({
    sortKey: key,
    sortDir: sort?.key === key ? sort.dir : ("none" as const),
    onSort: () => setSort((current) => (current?.key === key ? (current.dir === "asc" ? { key, dir: "desc" as const } : null) : { key, dir: key === "name" || key === "env" ? ("asc" as const) : ("desc" as const) })),
    className: sort?.key === key ? undefined : "[&_svg]:opacity-0 hover:[&_svg]:opacity-60 focus-within:[&_svg]:opacity-60",
  });

  // nothing yet: what a RoE goes through, and the ways to begin; or a way to load the list again when it did not load
  if (rows.length === 0) {
    if (loadError) {
      return (
        <div className="flex flex-col items-start gap-3 rounded-lg border border-dashed border-border px-6 py-10">
          <span className="text-sm text-muted-foreground">{t("RoE 목록을 불러오지 못했습니다")}</span>
          <Button appearance="secondary" icon={<RefreshCw className="size-4" />} label={t("다시 불러오기")} onClick={onRefresh} />
        </div>
      );
    }
    return (
      <div className="flex min-h-[58vh] flex-col items-center justify-center gap-5 px-4 py-10">
        {picker}
        <button type="button" onClick={() => pick.current?.click()} onDragOver={(event) => event.preventDefault()} onDrop={(event) => { event.preventDefault(); onUpload(event.dataTransfer.files[0]); }} className="flex w-full max-w-xl flex-col items-center gap-2 rounded-xl border border-dashed border-border bg-transparent px-6 py-12 shadow-none hover:border-primary/50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">
          <Upload className="size-6 text-muted-foreground" aria-hidden />
          <span className="text-base font-medium">{t("정책 문서 올리기")}</span>
          <span className="text-xs text-muted-foreground">PDF, DOCX, XLSX, CSV, TXT, MD, JSON, YAML · 20MB</span>
        </button>
        <div className="flex items-center gap-5 text-sm">
          <button type="button" onClick={onTemplates} className="border-0 bg-transparent p-0 text-muted-foreground shadow-none underline-offset-2 hover:text-foreground hover:underline">{t("템플릿에서 시작")}</button>
          <button type="button" onClick={onBlank} className="border-0 bg-transparent p-0 text-muted-foreground shadow-none underline-offset-2 hover:text-foreground hover:underline">{t("새 RoE")}</button>
        </div>
      </div>
    );
  }

  // A column no RoE fills is left out rather than drawn as a column of dashes.
  const hasApproval = shown.some((row) => row.latest.status === "approved" && row.latest.approved_at);
  const hasExceptions = shown.some((row) => (row.policy.exceptions ?? []).length > 0);
  const indent = shown.some((row) => hasSwitch(row.latest));
  const count = (state: State) => rows.filter((row) => STATE_OF(row.latest) === state).length;
  return (
    <>
      {picker}
      <div className="flex flex-wrap items-center gap-2">
        <Search inline value={query} onChange={(_event: unknown, change: { value: string }) => setQuery(change.value)} placeholder={t("RoE, 환경, 회사 검색")} style={{ width: 260, flex: "none" }} />
        <FacetSelect label={t("상태")} options={(["approved", "open", "retired"] as State[]).map((state) => ({ value: state, label: t(STATE_WORD[state]), count: count(state) }))} selected={states} onChange={setStates} />
        {shown.length !== rows.length && <span className="text-xs tabular-nums text-muted-foreground" role="status">{t("{n}개 중 {m}개", { n: rows.length, m: shown.length })}</span>}
        <div className="ml-auto flex items-center gap-2">
          <Button appearance="subtle" aria-label={t("새로 고침")} title={t("새로 고침")} onClick={onRefresh}><RefreshCw className="size-4" strokeWidth={1.5} aria-hidden /></Button>
          <Button appearance="secondary" label={t("새 RoE")} onClick={onBlank} />
          <Button appearance="primary" label={t("문서 올리기")} onClick={() => pick.current?.click()} />
        </div>
      </div>
      {shown.length === 0 ? (
        <div className="rounded-lg border border-dashed border-border px-6 py-14 text-center text-sm text-muted-foreground">{t("조건에 맞는 RoE가 없습니다")}</div>
      ) : (
        <Table stripeRows headType="inline" className="[&_td]:whitespace-nowrap">
          <Table.Head>
            <Table.HeadCell {...sortProps("state")}>{t("상태")}</Table.HeadCell>
            <Table.HeadCell {...sortProps("name")}>{t("RoE")}</Table.HeadCell>
            <Table.HeadCell {...sortProps("env")}>{t("환경")}</Table.HeadCell>
            <Table.HeadCell {...sortProps("version")} align="right" className={cn(sortProps("version").className, "hidden xl:table-cell")}>{t("버전")}</Table.HeadCell>
            <Table.HeadCell {...sortProps("targets")} align="right" className={cn(sortProps("targets").className, "hidden xl:table-cell")}>{t("대상")}</Table.HeadCell>
            <Table.HeadCell>{t("영향 제한")}</Table.HeadCell>
            {hasExceptions && <Table.HeadCell align="right">{t("예외")}</Table.HeadCell>}
            <Table.HeadCell {...sortProps("period")}>{t("유효 기간")}</Table.HeadCell>
            {hasApproval && <Table.HeadCell>{t("승인")}</Table.HeadCell>}
            <Table.HeadCell {...sortProps("modified")} className={cn(sortProps("modified").className, "hidden xl:table-cell")}>{t("수정")}</Table.HeadCell>
            <Table.HeadCell aria-label={t("복제")} />
          </Table.Head>
          <Table.Body>
            {shown.map((row) => {
              const { latest, policy } = row;
              return (
                <Table.Row key={row.key} data={row} onClick={() => onOpen(latest)}>
                  <Table.Cell><StateMark item={latest} indent={indent} busy={switching === latest.id} onToggle={(item, active) => void toggle(item, active)} /></Table.Cell>
                  <Table.Cell className="max-w-[16rem]"><span className="block truncate font-medium" title={latest.label}>{latest.label}</span><span className="block truncate font-mono text-xs text-muted-foreground">{latest.company_id} / {latest.engagement_id}</span></Table.Cell>
                  <Table.Cell>{latest.environment_id || "—"}</Table.Cell>
                  <Table.Cell align="right" className="hidden xl:table-cell"><span className="whitespace-nowrap tabular-nums">v{latest.version}{row.count > 1 && <span className="text-muted-foreground"> · {t("이력 {n}", { n: row.count })}</span>}</span></Table.Cell>
                  <Table.Cell align="right" className="hidden xl:table-cell"><span className="tabular-nums">{policy.scope_rules.filter((rule) => rule.value.trim()).length}</span></Table.Cell>
                  <Table.Cell><span className={cn("whitespace-nowrap tabular-nums", !(policy as unknown as { impact_policy?: unknown }).impact_policy && "text-muted-foreground")}>{impactText(policy)}</span></Table.Cell>
                  {hasExceptions && <Table.Cell align="right"><span className="tabular-nums">{(policy.exceptions ?? []).length || "—"}</span></Table.Cell>}
                  <Table.Cell><span className="whitespace-nowrap tabular-nums text-muted-foreground">{periodText(latest.valid_from, latest.valid_until)}</span></Table.Cell>
                  {hasApproval && <Table.Cell>{latest.status === "approved" && latest.approved_at ? <><span className="block whitespace-nowrap">{latest.approved_by || "—"}</span><span className="block whitespace-nowrap tabular-nums text-xs text-muted-foreground">{stamp(latest.approved_at)}</span></> : <span className="text-muted-foreground">—</span>}</Table.Cell>}
                  <Table.Cell className="hidden xl:table-cell"><span className="whitespace-nowrap tabular-nums text-muted-foreground">{stamp(latest.updated_at ?? latest.created_at)}</span></Table.Cell>
                  <Table.Cell><span onClick={(event) => event.stopPropagation()}><Button appearance="subtle" label={t("복제")} onClick={() => onDuplicate(latest)} /></span></Table.Cell>
                </Table.Row>
              );
            })}
          </Table.Body>
        </Table>
      )}
    </>
  );
}
