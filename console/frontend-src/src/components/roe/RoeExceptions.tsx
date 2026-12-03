import { useState } from "react";
import { t } from "@/i18n";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { Table } from "@/components/ui/kit";
import { periodText } from "./format";
import { ACTIONS, actionName, type RoeException } from "./model";

const local = (date: Date) => new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
const state = (item: RoeException, now: number): "active" | "pending" | "expired" => (now > new Date(item.until).getTime() ? "expired" : now < new Date(item.from).getTime() ? "pending" : "active");
const STATE_WORD = { active: "유효", pending: "예정", expired: "만료" } as const;
const blank = (author: string): RoeException => ({ id: "", effect: "allow", target: "", action: "*", from: local(new Date()), until: local(new Date(Date.now() + 7 * 86400000)), memo: "", author });

/**
 * Exceptions to the RoE, kept beside it as Logpresso keeps a scenario's exception rules: each has a rule, a memo, a period it holds for and
 * who wrote it. An allow stands in for an approval (a deny is never lifted); a deny blocks for the period.
 */
export function RoeExceptions({ exceptions, readonly, author, onChange }: { exceptions: RoeException[]; readonly: boolean; author: string; onChange: (next: RoeException[]) => void }) {
  const [draft, setDraft] = useState<RoeException | null>(null);
  const [ticked, setTicked] = useState<Set<string>>(new Set());
  const now = Date.now();
  const problem = draft && (!draft.target.trim() ? t("대상을 입력하세요") : !(new Date(draft.until).getTime() > new Date(draft.from).getTime()) ? t("종료는 시작보다 뒤여야 합니다") : !(new Date(draft.until).getTime() > now) ? t("종료는 지금보다 뒤여야 합니다") : "");
  const add = () => { if (!draft || problem) return; onChange([...exceptions, { ...draft, id: `${Date.now()}`, target: draft.target.trim() }]); setDraft(null); };
  const toggle = (id: string) => setTicked((current) => { const next = new Set(current); if (next.has(id)) next.delete(id); else next.add(id); return next; });
  const remove = (ids: Set<string>) => { onChange(exceptions.filter((item) => !ids.has(item.id))); setTicked(new Set()); };
  const expired = new Set(exceptions.filter((item) => state(item, now) === "expired").map((item) => item.id));

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <Button type="button" disabled={readonly || draft != null} onClick={() => setDraft(blank(author))}>{t("추가")}</Button>
        <Button type="button" variant="outline" disabled={readonly || ticked.size === 0} onClick={() => remove(ticked)}>{t("삭제")}</Button>
        <Button type="button" variant="outline" disabled={readonly || expired.size === 0} onClick={() => remove(expired)}>{t("만료된 규칙 삭제")}</Button>
        {readonly && <span className="text-xs text-muted-foreground">{t("승인된 버전의 예외는 새 버전에서만 바꿀 수 있습니다")}</span>}
      </div>

      {draft && (
        <div className="grid gap-3 rounded-lg border border-border bg-card p-4 md:grid-cols-2 xl:grid-cols-4">
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">{t("효과")}
            <Select value={draft.effect} onChange={(event) => setDraft({ ...draft, effect: event.target.value as RoeException["effect"] })}>
              <option value="allow">{t("사전 승인을 대신함")}</option><option value="deny">{t("임시 차단")}</option>
            </Select>
          </label>
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">{t("대상")}
            <Input value={draft.target} onChange={(event) => setDraft({ ...draft, target: event.target.value })} placeholder={t("호스트, IP, CIDR")} spellCheck={false} />
          </label>
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">{t("행위")}
            <Select value={draft.action} onChange={(event) => setDraft({ ...draft, action: event.target.value })}>
              <option value="*">{t("모든 행위")}</option>{ACTIONS.map(([id, name]) => <option key={id} value={id}>{t(name)}</option>)}
            </Select>
          </label>
          <span className="hidden xl:block" />
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">{t("유효 시작")}<Input type="datetime-local" value={draft.from} onChange={(event) => setDraft({ ...draft, from: event.target.value })} /></label>
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">{t("유효 종료")}<Input type="datetime-local" value={draft.until} onChange={(event) => setDraft({ ...draft, until: event.target.value })} /></label>
          <label className="flex flex-col gap-1 text-xs text-muted-foreground md:col-span-2">{t("메모")}<Input value={draft.memo} onChange={(event) => setDraft({ ...draft, memo: event.target.value })} placeholder={t("승인 번호나 사유")} maxLength={2000} /></label>
          <div className="flex items-center gap-2 md:col-span-2 xl:col-span-4">
            <Button type="button" disabled={Boolean(problem)} onClick={add}>{t("추가")}</Button>
            <Button type="button" variant="ghost" onClick={() => setDraft(null)}>{t("취소")}</Button>
            {problem && <span className="text-xs text-muted-foreground" role="status">{problem}</span>}
          </div>
        </div>
      )}

      {exceptions.length === 0 ? (
        <div className="rounded-lg border border-dashed border-border px-6 py-14 text-center text-sm text-muted-foreground">{t("등록된 예외가 없습니다")}</div>
      ) : (
        <Table stripeRows headType="inline">
          <Table.Head>
            <Table.HeadCell>{""}</Table.HeadCell><Table.HeadCell>{t("상태")}</Table.HeadCell><Table.HeadCell>{t("규칙")}</Table.HeadCell><Table.HeadCell>{t("메모")}</Table.HeadCell><Table.HeadCell>{t("유효 기간")}</Table.HeadCell><Table.HeadCell>{t("작성자")}</Table.HeadCell>
          </Table.Head>
          <Table.Body>
            {exceptions.map((item) => {
              const status = state(item, now);
              return (
                <Table.Row key={item.id} data={item}>
                  <Table.Cell><input type="checkbox" disabled={readonly} checked={ticked.has(item.id)} onChange={() => toggle(item.id)} aria-label={`${item.target} ${t("선택")}`} /></Table.Cell>
                  <Table.Cell><span className={status === "active" ? "font-medium" : "text-muted-foreground"}>{t(STATE_WORD[status])}</span></Table.Cell>
                  <Table.Cell>{item.effect === "allow" ? t("승인 대신") : t("임시 차단")} · <span className="font-mono text-xs">{item.target}</span> · {item.action === "*" ? t("모든 행위") : t(actionName(item.action))}</Table.Cell>
                  <Table.Cell><span className="text-muted-foreground">{item.memo}</span></Table.Cell>
                  <Table.Cell><span className="whitespace-nowrap tabular-nums text-muted-foreground">{periodText(item.from, item.until)}</span></Table.Cell>
                  <Table.Cell><span className="text-muted-foreground">{item.author}</span></Table.Cell>
                </Table.Row>
              );
            })}
          </Table.Body>
        </Table>
      )}
    </div>
  );
}
