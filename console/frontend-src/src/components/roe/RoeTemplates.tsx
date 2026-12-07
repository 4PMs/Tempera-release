import { Fragment, useEffect, useMemo, useState } from "react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { confirm } from "@/components/ui/confirm";
import { Segmented } from "@/components/ui/segmented";
import { Paginator, Search, Table } from "@/components/ui/kit";
import { shortTime } from "./format";
import { ExposureChart } from "./ExposureChart";
import { daysOf } from "./rebase";
import { Industry, IndustryIcon } from "./IndustryIcon";
import { POLICY_DECISION_LABEL, actionName, testTypeName, type Decision, type Policy } from "./model";

/** A template as the page holds it: its policy as it would open today, and for one the console's people saved, its id and when. */
export type StartPoint = { title: string; industry: string; policy: Policy; id?: string; createdAt?: string };

type Kind = "all" | "mine" | "builtin";
type Sort = "recent" | "name" | "targets";
const PAGE = 25;
const day = (iso?: string) => shortTime(iso);
const targets = (policy: Policy) => policy.scope_rules.filter((rule) => rule.value.trim() && rule.access_level !== "excluded").length;
/** Beyond this many templates the list gets its filters: with a handful, a table is all there is to look through. */
const MANY = 8;
/** The actions a template forbids or holds for approval, by name: this is what tells one industry's template from another. */
const actionsOf = (policy: Policy, decision: Decision) => policy.action_rules.filter((rule) => rule.decision === decision).map((rule) => t(actionName(rule.action)));

/**
 * Every template in one table with a preview beside it, so ten or a hundred of them can be looked through, narrowed, compared and cleaned
 * up the same way: a row is cheap, the picture of what it opens is shown for the one row that is looked at, and the ones people saved can
 * be ticked and deleted together. Choosing one opens it as a new RoE.
 */
export function RoeTemplates({ starts, onStart, onRename, onDelete, onDeleteMany }: {
  starts: StartPoint[]; onStart: (index: number) => void;
  onRename: (id: string, name: string, industry: string) => void; onDelete: (id: string) => void; onDeleteMany: (ids: string[]) => void;
}) {
  const [query, setQuery] = useState("");
  const [industry, setIndustry] = useState("");
  const [testType, setTestType] = useState("");
  const [kind, setKind] = useState<Kind>("all");
  const [sort, setSort] = useState<Sort>("recent");
  const [page, setPage] = useState(1);
  const [pickedKey, setPickedKey] = useState("");
  const [ticked, setTicked] = useState<Set<string>>(new Set());
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState("");
  const [field, setField] = useState("");

  const rows = useMemo(() => starts.map((start, index) => ({ start, index, key: start.id ?? `builtin:${start.title}` })), [starts]);
  const testTypes = useMemo(() => [...new Set(starts.map((start) => start.policy.test_type).filter(Boolean) as string[])], [starts]);
  const industries = useMemo(() => [...new Set(starts.map((start) => start.industry).filter(Boolean))].sort((a, b) => a.localeCompare(b)), [starts]);
  const mine = rows.filter((row) => row.start.id).length;
  const q = query.trim().toLowerCase();
  const shown = useMemo(() => {
    const kept = rows.filter((row) => (kind === "all" || (kind === "mine") === Boolean(row.start.id)) && (!industry || row.start.industry === industry) && (!testType || row.start.policy.test_type === testType) && (!q || `${row.start.title} ${row.start.industry}`.toLowerCase().includes(q)));
    const byRecent = (a: typeof kept[number], b: typeof kept[number]) => (b.start.createdAt ?? "").localeCompare(a.start.createdAt ?? "");
    return [...kept].sort((a, b) => (sort === "name" ? a.start.title.localeCompare(b.start.title) : sort === "targets" ? targets(b.start.policy) - targets(a.start.policy) : Number(Boolean(b.start.id)) - Number(Boolean(a.start.id)) || byRecent(a, b)));
  }, [rows, kind, industry, testType, q, sort]);
  const pages = Math.max(1, Math.ceil(shown.length / PAGE));
  const pageNo = Math.min(page, pages);
  const visible = shown.slice((pageNo - 1) * PAGE, pageNo * PAGE);
  // Nothing is chosen until a row is: the button that opens a RoE never acts on a template the person did not pick.
  const current = shown.find((row) => row.key === pickedKey);
  const filtersOn = rows.length > MANY || kind !== "all" || industry !== "" || testType !== "" || sort !== "recent";
  const at = useMemo(() => (current ? new Date(current.start.policy.valid_from) : new Date()), [current]);
  const tickedIds = [...ticked].filter((id) => rows.some((row) => row.start.id === id));

  useEffect(() => { setEditing(false); if (current) { setName(current.start.title); setField(current.start.industry); } }, [current?.key]); // eslint-disable-line react-hooks/exhaustive-deps
  const toggle = (id: string) => setTicked((previous) => { const next = new Set(previous); if (next.has(id)) next.delete(id); else next.add(id); return next; });
  const tickAllShown = () => setTicked((previous) => { const ids = visible.map((row) => row.start.id).filter(Boolean) as string[]; const all = ids.length > 0 && ids.every((id) => previous.has(id)); const next = new Set(previous); for (const id of ids) { if (all) next.delete(id); else next.add(id); } return next; });

  return (
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_380px]">
      <div className="flex min-w-0 flex-col gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <Search inline value={query} onChange={(_event: unknown, change: { value: string }) => { setQuery(change.value); setPage(1); }} placeholder={t("이름, 업종")} style={{ width: 260, flex: "none" }} />
          {filtersOn && industries.length > 1 && (
            <span role="group" aria-label={t("업종")} className="flex flex-wrap items-center gap-1">
              {industries.map((item) => (
                <button key={item} type="button" aria-pressed={industry === item} onClick={() => { setIndustry(industry === item ? "" : item); setPage(1); }} className={cn("inline-flex h-[30px] items-center gap-1.5 rounded-lg border bg-card px-2.5 text-xs shadow-none transition-colors hover:bg-accent/40", industry === item ? "border-foreground/50 text-foreground" : "border-border text-muted-foreground")}>
                  <IndustryIcon name={item} />{t(item)}
                </button>
              ))}
            </span>
          )}
          {filtersOn && testTypes.length > 1 && (
            <span role="group" aria-label={t("점검 유형")} className="flex flex-wrap items-center gap-1">
              {testTypes.map((item) => (
                <button key={item} type="button" aria-pressed={testType === item} onClick={() => { setTestType(testType === item ? "" : item); setPage(1); }} className={cn("inline-flex h-[30px] items-center rounded-lg border bg-card px-2.5 text-xs shadow-none transition-colors hover:bg-accent/40", testType === item ? "border-foreground/50 text-foreground" : "border-border text-muted-foreground")}>{t(testTypeName(item))}</button>
              ))}
            </span>
          )}
          {filtersOn && <Segmented size="sm" label={t("템플릿 종류")} value={kind} onChange={(next) => { setKind(next); setPage(1); }} options={[{ value: "all", label: t("전체"), count: rows.length }, { value: "mine", label: t("내 템플릿"), count: mine }, { value: "builtin", label: t("기본 제공"), count: rows.length - mine }]} />}
          {filtersOn && <Select className="w-32" value={sort} onChange={(event) => setSort(event.target.value as Sort)} aria-label={t("정렬")}>
            <option value="recent">{t("최근 순")}</option><option value="name">{t("이름 순")}</option><option value="targets">{t("대상 많은 순")}</option>
          </Select>}
          <span className="ml-auto flex items-center gap-2">
            {tickedIds.length > 0 && <Button type="button" variant="outline" size="sm" onClick={async () => { if (await confirm({ title: t("선택한 템플릿 {n}개를 삭제할까요?", { n: tickedIds.length }), description: t("이미 만든 RoE에는 영향이 없습니다."), destructive: true })) { onDeleteMany(tickedIds); setTicked(new Set()); } }}>{t("선택 삭제 {n}", { n: tickedIds.length })}</Button>}
            {shown.length !== rows.length && <span className="text-xs tabular-nums text-muted-foreground" role="status">{t("{n}개", { n: shown.length })}</span>}
          </span>
        </div>

        {shown.length === 0 ? <div className="rounded-lg border border-dashed border-border px-6 py-14 text-center text-sm text-muted-foreground">{rows.length === 0 ? t("템플릿이 없습니다") : t("조건에 맞는 템플릿이 없습니다")}</div> : (
          <div>
            <Table stripeRows headType="inline">
              <Table.Head>
                {mine > 0 && <Table.HeadCell><input type="checkbox" aria-label={t("보이는 내 템플릿 모두 선택")} checked={visible.some((row) => row.start.id) && visible.filter((row) => row.start.id).every((row) => ticked.has(row.start.id!))} onChange={tickAllShown} /></Table.HeadCell>}
                <Table.HeadCell>{t("이름")}</Table.HeadCell><Table.HeadCell>{t("업종")}</Table.HeadCell>{testTypes.length > 1 && <Table.HeadCell>{t("점검 유형")}</Table.HeadCell>}{mine > 0 && <Table.HeadCell>{t("종류")}</Table.HeadCell>}
                <Table.HeadCell align="right">{t("대상")}</Table.HeadCell><Table.HeadCell align="right">{t("기간")}</Table.HeadCell>{mine > 0 && <Table.HeadCell>{t("만든 날")}</Table.HeadCell>}
              </Table.Head>
              <Table.Body>
                {visible.map((row) => {
                  const { start } = row;
                  return (
                    <Table.Row key={row.key} data={row} selected={current?.key === row.key} tabIndex={0} aria-label={start.title} onClick={() => setPickedKey(row.key)} onKeyDown={(event: React.KeyboardEvent) => { if (event.target === event.currentTarget && (event.key === "Enter" || event.key === " ")) { event.preventDefault(); setPickedKey(row.key); } }}>
                      {mine > 0 && <Table.Cell><span onClick={(event) => event.stopPropagation()}>{start.id && <input type="checkbox" checked={ticked.has(start.id)} onChange={() => toggle(start.id!)} aria-label={`${start.title} ${t("선택")}`} />}</span></Table.Cell>}
                      <Table.Cell><span className="font-medium">{start.title}</span></Table.Cell>
                      <Table.Cell><span className="text-muted-foreground"><Industry name={start.industry} /></span></Table.Cell>
                      {testTypes.length > 1 && <Table.Cell><span className="text-muted-foreground">{t(testTypeName(start.policy.test_type))}</span></Table.Cell>}
                      {mine > 0 && <Table.Cell><span className="text-muted-foreground">{start.id ? t("내") : t("기본")}</span></Table.Cell>}
                      <Table.Cell align="right"><span className="tabular-nums">{targets(start.policy)}</span></Table.Cell>
                      <Table.Cell align="right"><span className="tabular-nums">{t("{n}일", { n: daysOf(start.policy.valid_from, start.policy.valid_until) })}</span></Table.Cell>
                      {mine > 0 && <Table.Cell><span className="whitespace-nowrap tabular-nums text-muted-foreground">{day(start.createdAt)}</span></Table.Cell>}
                    </Table.Row>
                  );
                })}
              </Table.Body>
            </Table>
            {pages > 1 && <Paginator current={pageNo} totalPages={pages} onChange={(_event: unknown, change: { page: number }) => setPage(change.page)} />}
          </div>
        )}
      </div>

      <aside aria-label={t("템플릿 미리보기")} className="flex flex-col gap-3 rounded-lg border border-border bg-card p-4 xl:sticky xl:top-0">
        {!current ? <p className="m-0 text-sm text-muted-foreground">{t("템플릿을 고르면 여기에 열어주는 범위가 보입니다")}</p> : (
          <>
            <div className="min-w-0">
              <span className="flex items-center gap-1.5 text-xs text-muted-foreground"><IndustryIcon name={current.start.industry} />{current.start.industry ? t(current.start.industry) : "—"}{current.start.policy.test_type ? ` · ${t(testTypeName(current.start.policy.test_type))}` : ""} · {current.start.id ? t("내 템플릿") : t("기본 제공")}</span>
              <span className="block truncate text-base font-medium" title={current.start.title}>{current.start.title}</span>
            </div>
            <ExposureChart policy={current.start.policy} at={at} list={false} />
            <dl className="m-0 grid grid-cols-[5.5rem_1fr] gap-x-3 gap-y-1 text-sm">
              {(["deny", "require_approval"] as const).map((decision) => { const names = actionsOf(current.start.policy, decision); return names.length > 0 ? <Fragment key={decision}><dt className="text-muted-foreground">{t(POLICY_DECISION_LABEL[decision])}</dt><dd className="m-0">{names.join(", ")}</dd></Fragment> : null; })}
              <dt className="text-muted-foreground">{t("요청 속도")}</dt><dd className="m-0 tabular-nums">{t("{n}/초 · 동시 {m}", { n: current.start.policy.operational_limits.requests_per_second, m: current.start.policy.operational_limits.concurrency })}</dd>
              <dt className="text-muted-foreground">{t("테스트")}</dt><dd className="m-0 tabular-nums">{t("{n}개", { n: (current.start.policy.test_cases ?? []).length })}</dd>
              <dt className="text-muted-foreground">{t("예외")}</dt><dd className="m-0 tabular-nums">{t("{n}개", { n: (current.start.policy.exceptions ?? []).length })}</dd>
            </dl>
            {editing && current.start.id ? (
              <div className="flex flex-col gap-2 border-t border-border pt-3">
                <Input value={name} onChange={(event) => setName(event.target.value)} aria-label={t("템플릿 이름")} maxLength={120} />
                <Input value={field} onChange={(event) => setField(event.target.value)} placeholder={t("업종")} aria-label={t("업종")} maxLength={40} />
                <span className="flex gap-2"><Button type="button" size="sm" disabled={!name.trim()} onClick={() => { onRename(current.start.id!, name, field); setEditing(false); }}>{t("저장")}</Button><Button type="button" variant="ghost" size="sm" onClick={() => setEditing(false)}>{t("취소")}</Button></span>
              </div>
            ) : (
              <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
                <Button type="button" onClick={() => onStart(current.index)}>{t("이 템플릿으로 새 RoE")}</Button>
                {current.start.id && <Button type="button" variant="outline" onClick={() => setEditing(true)}>{t("이름·업종 바꾸기")}</Button>}
                {current.start.id && <Button type="button" variant="ghost" onClick={async () => { if (await confirm({ title: t("이 템플릿을 삭제할까요?"), description: t("이미 만든 RoE에는 영향이 없습니다."), destructive: true })) onDelete(current.start.id!); }}>{t("삭제")}</Button>}
              </div>
            )}
          </>
        )}
      </aside>
    </div>
  );
}
