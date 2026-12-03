import { useMemo, useState } from "react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Button, Search, Table } from "@/components/ui/kit";
import { FacetSelect } from "@/components/ui/facet-select";
import { RefreshCw } from "@/components/ui/icons";
import { periodText, shortTime } from "./format";
import { groupKeyOf, statusWord, type Policy, type RoeRecord } from "./model";

type State = "approved" | "open" | "retired";
const STATE_OF = (item: RoeRecord): State => (item.status === "approved" ? "approved" : item.status === "retired" ? "retired" : "open");
const STATE_WORD: Record<State, string> = { approved: "승인", open: "초안·검토", retired: "폐기" };
type SortKey = "state" | "name" | "env" | "version" | "targets" | "period" | "modified";

/** A RoE's state as the other analysis tables mark one: a dot and the word. Approved is filled, a RoE still being written is an open ring, a retired one is faint. */
function StateMark({ item }: { item: RoeRecord }) {
  const state = STATE_OF(item);
  return (
    <span className={cn("inline-flex items-center gap-2 whitespace-nowrap", state !== "approved" && "text-muted-foreground")}>
      <i className={cn("block size-2 rounded-full", state === "approved" ? "bg-chart-ink" : state === "open" ? "border-[1.5px] border-foreground/60" : "bg-muted-foreground/40")} aria-hidden />
      {t(statusWord(item))}
    </span>
  );
}

/** What a RoE goes through before it is enforced, as the editor has it: written, tried against requests, then reviewed and approved. */
const FLOW: string[][] = [
  ["작성", "대상 · 행위 권한", "운영 제한 · 예외"],
  ["검증", "시뮬레이터", "테스트 케이스"],
  ["승인 · 게시", "검토 요청 뒤 승인", "승인된 버전은 읽기 전용"],
];

/**
 * The RoEs, one row each (its newest version), laid out as the other analysis lists are: search and filter on the left, the one action on
 * the right, a table with sortable headers whose row opens the RoE. With none, the page is what a RoE goes through and the ways to begin.
 */
export function RoeList({ items, policyOf, loadError, onOpen, onDuplicate, onRefresh, onBlank, onDocument, onTemplates }: {
  items: RoeRecord[]; policyOf: (item: RoeRecord) => Policy; loadError: boolean;
  onOpen: (item: RoeRecord) => void; onDuplicate: (item: RoeRecord) => void; onRefresh: () => void;
  /** An empty RoE to fill in. */ onBlank: () => void; /** An editor that opens on the document to read. */ onDocument: () => void; /** Opens the templates page. */ onTemplates: () => void;
}) {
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
        default: return row.latest.created_at ?? "";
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
          <Button appearance="secondary" icon={<RefreshCw />} label={t("다시 불러오기")} onClick={onRefresh} />
        </div>
      );
    }
    return (
      <div className="flex min-h-[58vh] flex-col items-center justify-center gap-10 px-4 py-10 text-center">
        <span className="text-base font-medium">{t("아직 RoE가 없습니다")}</span>
        <ol className="m-0 grid w-full max-w-3xl list-none grid-cols-1 gap-6 p-0 text-left sm:grid-cols-3">
          {FLOW.map(([title, ...lines], index) => (
            <li key={title} className="flex flex-col gap-1.5 border-t border-foreground/30 pt-3">
              <span className="text-xs tabular-nums text-muted-foreground">{index + 1}</span>
              <span className="text-sm font-medium">{t(title)}</span>
              {lines.map((line) => <span key={line} className="text-xs text-muted-foreground">{t(line)}</span>)}
            </li>
          ))}
        </ol>
        <div className="flex flex-wrap items-center justify-center gap-2">
          <Button appearance="primary" label={t("새 RoE")} onClick={onBlank} />
          <Button appearance="secondary" label={t("템플릿에서 시작")} onClick={onTemplates} />
          <Button appearance="subtle" label={t("문서에서 시작")} onClick={onDocument} />
        </div>
      </div>
    );
  }

  const count = (state: State) => rows.filter((row) => STATE_OF(row.latest) === state).length;
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <Search inline value={query} onChange={(_event: unknown, change: { value: string }) => setQuery(change.value)} placeholder={t("RoE, 환경, 회사 검색")} style={{ width: 260, flex: "none" }} />
        <FacetSelect label={t("상태")} options={(["approved", "open", "retired"] as State[]).map((state) => ({ value: state, label: t(STATE_WORD[state]), count: count(state) }))} selected={states} onChange={setStates} />
        <span className="text-xs tabular-nums text-muted-foreground" role="status">{t("{n}개 중 {m}개", { n: rows.length, m: shown.length })}</span>
        <div className="ml-auto flex items-center gap-2">
          <Button appearance="subtle" icon={<RefreshCw />} label={t("새로 고침")} onClick={onRefresh} />
          <Button appearance="secondary" label={t("템플릿")} onClick={onTemplates} />
          <Button appearance="primary" label={t("새 RoE")} onClick={onBlank} />
        </div>
      </div>
      {shown.length === 0 ? (
        <div className="rounded-lg border border-dashed border-border px-6 py-14 text-center text-sm text-muted-foreground">{t("조건에 맞는 RoE가 없습니다")}</div>
      ) : (
        <Table stripeRows headType="inline">
          <Table.Head>
            <Table.HeadCell {...sortProps("state")}>{t("상태")}</Table.HeadCell>
            <Table.HeadCell {...sortProps("name")}>{t("RoE")}</Table.HeadCell>
            <Table.HeadCell {...sortProps("env")}>{t("환경")}</Table.HeadCell>
            <Table.HeadCell {...sortProps("version")} align="right">{t("버전")}</Table.HeadCell>
            <Table.HeadCell {...sortProps("targets")} align="right">{t("대상")}</Table.HeadCell>
            <Table.HeadCell>{t("허용 · 승인 · 금지")}</Table.HeadCell>
            <Table.HeadCell align="right">{t("예외")}</Table.HeadCell>
            <Table.HeadCell {...sortProps("period")}>{t("유효 기간")}</Table.HeadCell>
            <Table.HeadCell {...sortProps("modified")}>{t("수정")}</Table.HeadCell>
            <Table.HeadCell aria-label={t("복제")} />
          </Table.Head>
          <Table.Body>
            {shown.map((row) => {
              const { latest, policy } = row;
              const decisions = (kind: string) => policy.action_rules.filter((rule) => rule.decision === kind).length;
              return (
                <Table.Row key={row.key} data={row} onClick={() => onOpen(latest)}>
                  <Table.Cell><StateMark item={latest} /></Table.Cell>
                  <Table.Cell><span className="block font-medium">{latest.label}</span><span className="block font-mono text-xs text-muted-foreground">{latest.company_id} / {latest.engagement_id}</span></Table.Cell>
                  <Table.Cell>{latest.environment_id || "—"}</Table.Cell>
                  <Table.Cell align="right"><span className="tabular-nums">v{latest.version}{row.count > 1 && <span className="text-muted-foreground"> · {row.count}</span>}</span></Table.Cell>
                  <Table.Cell align="right"><span className="tabular-nums">{policy.scope_rules.filter((rule) => rule.value.trim()).length}</span></Table.Cell>
                  <Table.Cell><span className="whitespace-nowrap tabular-nums">{decisions("allow")} · {decisions("require_approval")} · {decisions("deny")}</span></Table.Cell>
                  <Table.Cell align="right"><span className="tabular-nums">{(policy.exceptions ?? []).length || "—"}</span></Table.Cell>
                  <Table.Cell><span className="whitespace-nowrap tabular-nums text-muted-foreground">{periodText(latest.valid_from, latest.valid_until)}</span></Table.Cell>
                  <Table.Cell><span className="whitespace-nowrap tabular-nums text-muted-foreground">{shortTime(latest.created_at)}</span></Table.Cell>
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
