import { useCallback, useEffect, useRef, useState } from "react";
import { api, type RunSchedule } from "@/api/client";
import { t } from "@/i18n";
import { Field } from "@/components/ui/field";
import { Button, Message, Modal, Select, Text } from "@/components/ui/kit";
import type { useRunForm } from "./useRunForm";

type Form = ReturnType<typeof useRunForm>;
type Kind = "once" | "every" | "daily";

const KIND_LABEL: Record<Kind, string> = { once: "한 번", every: "일정 간격마다", daily: "매일" };
const pad = (n: number) => String(n).padStart(2, "0");
const local = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "—");

/** What the page has now, started later: once at a time, every so many minutes, or every day at a time. The server runs them, so this page need not stay open. */
export function ScheduleManager({ form, open, onClose, canSchedule }: { form: Form; open: boolean; onClose: () => void; canSchedule: boolean }) {
  const returnFocus = useRef<null>(null);
  const [items, setItems] = useState<RunSchedule[]>([]);
  const [name, setName] = useState("");
  const [kind, setKind] = useState<Kind>("once");
  const [at, setAt] = useState("");
  const [minutes, setMinutes] = useState("60");
  const [time, setTime] = useState("03:00");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(() => api.getRunSchedules().then((body) => setItems(body.schedules)).catch(() => setItems([])), []);
  useEffect(() => { if (open) { void load(); setError(""); } }, [open, load]);

  const run = async (action: () => Promise<unknown>, failed: string) => {
    setBusy(true); setError("");
    try { await action(); await load(); } catch (failure) { setError(failure instanceof Error ? failure.message : failed); } finally { setBusy(false); }
  };
  /** The server keeps times in UTC: a time of day or a date typed here is local. */
  const when = () => {
    if (kind === "every") return minutes;
    if (kind === "once") return at ? new Date(at).toISOString() : "";
    const [hour, minute] = time.split(":").map(Number);
    const moment = new Date(); moment.setHours(hour, minute, 0, 0);
    return `${pad(moment.getUTCHours())}:${pad(moment.getUTCMinutes())}`;
  };
  const create = () => run(async () => {
    await api.createRunSchedule({ name: name.trim(), kind, when: when(), requests: form.buildRequests() as unknown as Record<string, unknown>[], snapshot: form.snapshot() });
    setName("");
  }, t("예약하지 못했습니다"));
  const ready = canSchedule && name.trim() !== "" && (kind !== "once" || at !== "") && (kind !== "daily" || time !== "");

  return (
    <Modal open={open} returnFocus={returnFocus} onRequestClose={onClose} style={{ width: 560 }}>
      <Modal.Header title={t("예약 실행")} onRequestClose={onClose} />
      <Modal.Body>
        <div className="flex flex-col gap-5">
          {items.length > 0 ? (
            <ul className="m-0 list-none divide-y divide-border overflow-hidden rounded-lg border border-border p-0">
              {items.map((item) => (
                <li key={item.schedule_id} className="flex flex-col gap-1 px-3 py-2 text-sm">
                  <div className="flex items-center gap-2">
                    <span className="min-w-0 flex-1 truncate">{item.name}</span>
                    <span className="shrink-0 text-xs text-muted-foreground">{item.enabled ? t("다음 {at}", { at: local(item.next_at) }) : t("꺼짐")}</span>
                    <Button appearance="subtle" label={item.enabled ? t("끄기") : t("켜기")} disabled={busy} onClick={() => void run(() => api.setRunSchedule(item.schedule_id, !item.enabled), t("바꾸지 못했습니다"))} />
                    <Button appearance="subtle" label={t("삭제")} disabled={busy} onClick={() => void run(() => api.deleteRunSchedule(item.schedule_id), t("삭제하지 못했습니다"))} />
                  </div>
                  <span className="text-xs text-muted-foreground">{t(KIND_LABEL[item.kind])} · {t("Run {n}개", { n: item.run_count })}{item.last_run_at ? ` · ${t("마지막 {at}", { at: local(item.last_run_at) })}` : ""}</span>
                  {item.last_error && <span className="text-xs text-destructive">{item.last_error}</span>}
                </li>
              ))}
            </ul>
          ) : <p className="m-0 text-sm text-muted-foreground">{t("예약한 실행이 없습니다")}</p>}
          <div className="flex flex-col gap-4">
            <Field label={t("이름")} required><Text value={name} autoComplete="off" onChange={(_event: unknown, change: { value: string }) => setName(change.value)} /></Field>
            <Field label={t("반복")}>
              <Select value={kind} onChange={(_event: unknown, change: { value?: string | number | boolean }) => setKind(String(change.value) as Kind)}>
                {(Object.keys(KIND_LABEL) as Kind[]).map((key) => <Select.Option key={key} value={key} label={t(KIND_LABEL[key])} />)}
              </Select>
            </Field>
            {kind === "once" && <Field label={t("시작 시각")}><input type="datetime-local" value={at} onChange={(event) => setAt(event.target.value)} className="h-9 w-full rounded-lg border border-input bg-background px-3 text-sm" /></Field>}
            {kind === "every" && <Field label={t("간격(분)")}><Text type="number" value={minutes} onChange={(_event: unknown, change: { value: string }) => setMinutes(change.value)} /></Field>}
            {kind === "daily" && <Field label={t("매일 시각")}><input type="time" value={time} onChange={(event) => setTime(event.target.value)} className="h-9 w-full rounded-lg border border-input bg-background px-3 text-sm" /></Field>}
            <p className="m-0 text-xs text-muted-foreground">{canSchedule ? t("지금 페이지의 설정으로 만들어지는 Run {n}개를 예약합니다. 간격은 5분 이상입니다", { n: form.total }) : t("시나리오와 모델을 먼저 고르세요")}</p>
          </div>
          {error && <Message type="error">{error}</Message>}
        </div>
      </Modal.Body>
      <Modal.Footer>
        <Button appearance="secondary" label={t("닫기")} onClick={onClose} />
        <Button appearance="primary" label={t("예약")} disabled={busy || !ready} onClick={() => void create()} />
      </Modal.Footer>
    </Modal>
  );
}
