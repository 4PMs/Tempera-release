import { useState } from "react";
import { t } from "@/i18n";
import type { MemoryCandidate } from "@/api/client";
import { Checkbox } from "@/components/ui/field";
import { Sheet } from "@/components/ui/sheet";
import { Button } from "@/components/ui/kit";
import { CONCLUSION_LABEL } from "@/components/scenario-library/conclusion";
import { useKorean } from "@/lib/koreanText";
import { relTime } from "./shared";

function CandidateRow({ item, ko, checked, onToggle, action }: { item: MemoryCandidate; ko: (text: string) => string; checked?: boolean; onToggle?: () => void; action?: React.ReactNode }) {
  const conclusion = item.conclusion && item.conclusion in CONCLUSION_LABEL ? t(CONCLUSION_LABEL[item.conclusion as keyof typeof CONCLUSION_LABEL]) : "";
  const meta = [item.scenario, item.model, conclusion, relTime(item.started_at)].filter(Boolean).join(" · ");
  return (
    <li className="flex items-start gap-3 border-b border-border px-5 py-3 last:border-b-0">
      {onToggle && <span className="pt-0.5"><Checkbox checked={Boolean(checked)} onChange={onToggle}><span className="sr-only">{item.run_id}</span></Checkbox></span>}
      <div className="min-w-0 flex-1">
        <code className="block break-all font-mono text-sm font-medium">{item.run_id}</code>
        <p className="m-0 mt-0.5 text-xs text-muted-foreground">{meta}</p>
        {item.finding_count > 0
          ? <p className="m-0 mt-1.5 text-sm">{item.findings.map((found) => ko(found.title)).join(" · ")}{item.finding_count > item.findings.length ? ` 외 ${item.finding_count - item.findings.length}개` : ""}<span className="ml-2 text-xs text-muted-foreground">{`취약점 항목 ${item.finding_count}개 추가`}</span></p>
          : <p className="m-0 mt-1.5 text-sm text-muted-foreground">{item.source === "benchmark_worker" ? "벤치마크 결과를 기록합니다. 취약점 청크는 추가되지 않습니다" : "확인된 취약점 없이 Run 실행 기록을 보관합니다"}</p>}
      </div>
      {action}
    </li>
  );
}

/**
 * Finished Runs wait here until someone approves them: a Run enters the memory the agent retrieves from only when it is ticked and approved (nothing is ticked to
 * begin with), and the ones that are not wanted are turned down and stop being offered. Each row names the confirmed weaknesses that would be added.
 */
export function ApprovalSheet({ pending, declined, busy, onApprove, onDecline, onClose }: {
  pending: MemoryCandidate[]; declined: MemoryCandidate[]; busy: boolean;
  onApprove: (runIds: string[]) => void; onDecline: (runIds: string[]) => void; onClose: () => void;
}) {
  const [ticked, setTicked] = useState<Set<string>>(() => new Set());
  const ko = useKorean([...pending, ...declined].flatMap((item) => item.findings.map((found) => found.title)));
  const picked = pending.filter((item) => ticked.has(item.run_id)).map((item) => item.run_id);
  const flip = (id: string) => setTicked((current) => { const next = new Set(current); if (!next.delete(id)) next.add(id); return next; });
  return (
    <Sheet open onClose={onClose} title="Run 승인" bodyClassName="flex min-h-[calc(100dvh-3.25rem)] flex-col p-0">
      <div className="flex flex-1 flex-col">
        {pending.length === 0 ? <p className="m-0 px-5 py-6 text-sm text-muted-foreground">승인을 기다리는 Run이 없습니다</p> : (
          <>
            <div className="flex items-center justify-between border-b border-border px-5 py-3 text-sm">
              <Checkbox checked={picked.length === pending.length} onChange={(on) => setTicked(on ? new Set(pending.map((item) => item.run_id)) : new Set())}>전체 선택</Checkbox>
              <span className="tabular-nums text-muted-foreground">{`${picked.length} / ${pending.length}개 선택`}</span>
            </div>
            <ul className="m-0 list-none p-0">{pending.map((item) => <CandidateRow key={item.run_id} item={item} ko={ko} checked={ticked.has(item.run_id)} onToggle={() => flip(item.run_id)} />)}</ul>
          </>
        )}
        {declined.length > 0 && (
          <details className="border-t border-border">
            <summary className="cursor-pointer select-none px-5 py-3 text-sm text-muted-foreground">{`제외한 Run ${declined.length}개`}</summary>
            <ul className="m-0 list-none p-0">
              {declined.map((item) => <CandidateRow key={item.run_id} item={item} ko={ko} action={<Button appearance="secondary" label="승인" disabled={busy} onClick={() => onApprove([item.run_id])} />} />)}
            </ul>
          </details>
        )}
      </div>
      <div className="sticky bottom-0 mt-auto flex shrink-0 items-center justify-end gap-2 border-t border-border bg-background px-5 py-3">
        <Button appearance="secondary" label="제외" disabled={busy || picked.length === 0} onClick={() => onDecline(picked)} />
        <Button appearance="primary" label={picked.length > 0 ? `승인하고 추가 ${picked.length}` : "승인하고 추가"} disabled={busy || picked.length === 0} onClick={() => onApprove(picked)} />
      </div>
    </Sheet>
  );
}
