import { useState } from "react";
import { t } from "@/i18n";
import { Button } from "@/components/ui/button";
import { Table } from "@/components/ui/kit";
import { diffPolicies } from "./diff";
import { shortTime } from "./format";
import { statusWord, type Policy, type RoeRecord } from "./model";

export type Version = { record: RoeRecord; policy: Policy };
const SHOWN = 3;

/** Version cards, newest first, as Logpresso lists a scenario's history: when, who, which version, what changed from the one before. */
function Card({ version, before, openId, picked, canPick, onPick, onRestore, onDuplicate }: { version: Version; before?: Version; openId?: number; picked: boolean; canPick: boolean; onPick: () => void; onRestore: (record: RoeRecord) => void; onDuplicate: (record: RoeRecord) => void }) {
  const [all, setAll] = useState(false);
  const { record } = version;
  const changes = diffPolicies(before?.policy, version.policy);
  const shown = all ? changes : changes.slice(0, SHOWN);
  const when = record.created_at ? shortTime(record.created_at) : "—";
  return (
    <li className="rounded-lg border border-border bg-card px-4 py-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <input type="checkbox" checked={picked} disabled={!picked && !canPick} onChange={onPick} aria-label={`${t("버전 {n}", { n: record.version })} ${t("비교에 넣기")}`} />
        <span className="font-medium tabular-nums">{t("버전 {n}", { n: record.version })}</span>
        <span className="text-sm text-muted-foreground tabular-nums">{when}</span>
        <span className="text-sm">{t(statusWord(record))}{record.approved_by ? ` · ${record.approved_by}` : ""}</span>
        {record.id === openId && <span className="text-xs text-muted-foreground">{t("지금 열려 있음")}</span>}
        {record.original_sha256 && <span className="font-mono text-xs text-muted-foreground" title={record.original_sha256}>sha256 {record.original_sha256.slice(0, 8)}</span>}
        <span className="ml-auto flex items-center gap-2">
          {record.id !== openId && <Button type="button" variant="outline" size="sm" onClick={() => onRestore(record)}>{t("복원")}</Button>}
          <Button type="button" variant="outline" size="sm" onClick={() => onDuplicate(record)}>{t("복제")}</Button>
        </span>
      </div>
      {before == null ? <p className="m-0 mt-2 text-sm text-muted-foreground">{t("첫 버전")}</p> : changes.length === 0 ? <p className="m-0 mt-2 text-sm text-muted-foreground">{t("변경 사항이 없습니다")}</p> : (
        <ul className="m-0 mt-2 flex list-none flex-col gap-1 p-0 text-sm">
          {shown.map((change, index) => <li key={index}><span className="font-medium">{t(change.item)}</span> <span className="text-muted-foreground">{change.from}</span> → {change.to}</li>)}
          {changes.length > SHOWN && <li><button type="button" onClick={() => setAll((value) => !value)} className="border-0 bg-transparent p-0 text-xs text-primary shadow-none hover:underline">{all ? t("접기") : t("{n}개 더 보기", { n: changes.length - SHOWN })}</button></li>}
        </ul>
      )}
    </li>
  );
}

/** Two versions side by side: every item that differs, what it was in the older and what it is in the newer (OpenFGA's playground compares two model versions the same way). */
function Compare({ older, newer, onClose }: { older: Version; newer: Version; onClose: () => void }) {
  const changes = diffPolicies(older.policy, newer.policy);
  return (
    <section aria-label={t("버전 비교")} className="overflow-hidden rounded-lg border border-border bg-card">
      <div className="flex flex-wrap items-center gap-3 border-b border-border px-4 py-2">
        <span className="font-medium">{t("버전 {n}", { n: older.record.version })} ↔ {t("버전 {n}", { n: newer.record.version })}</span>
        <span className="text-sm tabular-nums text-muted-foreground">{t("다른 항목 {n}개", { n: changes.length })}</span>
        <Button type="button" variant="ghost" size="sm" className="ml-auto" onClick={onClose}>{t("비교 끝내기")}</Button>
      </div>
      {changes.length === 0 ? <p className="m-0 px-4 py-6 text-center text-sm text-muted-foreground">{t("두 버전은 같습니다")}</p> : (
        <Table stripeRows headType="inline">
          <Table.Head>
            <Table.HeadCell>{t("항목")}</Table.HeadCell><Table.HeadCell>{t("버전 {n}", { n: older.record.version })}</Table.HeadCell><Table.HeadCell>{t("버전 {n}", { n: newer.record.version })}</Table.HeadCell>
          </Table.Head>
          <Table.Body>
            {changes.map((change, index) => (
              <Table.Row key={index} data={change}><Table.Cell><span className="font-medium">{t(change.item)}</span></Table.Cell><Table.Cell><span className="text-muted-foreground">{change.from}</span></Table.Cell><Table.Cell>{change.to}</Table.Cell></Table.Row>
            ))}
          </Table.Body>
        </Table>
      )}
    </section>
  );
}

export function RoeHistory({ versions, openId, onRestore, onDuplicate }: { versions: Version[]; openId?: number; onRestore: (record: RoeRecord) => void; onDuplicate: (record: RoeRecord) => void }) {
  const [picked, setPicked] = useState<number[]>([]);
  const [comparing, setComparing] = useState(false);
  const sorted = [...versions].sort((a, b) => b.record.version - a.record.version);
  if (sorted.length === 0) return <div className="rounded-lg border border-dashed border-border px-6 py-14 text-center text-sm text-muted-foreground">{t("저장된 버전이 없습니다")}</div>;
  const toggle = (id: number) => { setComparing(false); setPicked((current) => (current.includes(id) ? current.filter((item) => item !== id) : current.length < 2 ? [...current, id] : current)); };
  const pair = sorted.filter((version) => picked.includes(version.record.id)).sort((a, b) => a.record.version - b.record.version);
  return (
    <div className="flex flex-col gap-3">
      {sorted.length > 1 && (
        <div className="flex items-center gap-3 text-xs text-muted-foreground">
          <span>{t("두 버전을 골라 비교할 수 있습니다")}</span>
          <Button type="button" variant="outline" size="sm" disabled={pair.length !== 2} onClick={() => setComparing(true)}>{t("선택한 두 버전 비교")}</Button>
        </div>
      )}
      {comparing && pair.length === 2 && <Compare older={pair[0]} newer={pair[1]} onClose={() => setComparing(false)} />}
      <ul className="m-0 flex list-none flex-col gap-3 p-0">
        {sorted.map((version, index) => <Card key={version.record.id} version={version} before={sorted[index + 1]} openId={openId} picked={picked.includes(version.record.id)} canPick={picked.length < 2} onPick={() => toggle(version.record.id)} onRestore={onRestore} onDuplicate={onDuplicate} />)}
      </ul>
    </div>
  );
}
