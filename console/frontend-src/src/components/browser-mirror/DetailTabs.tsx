import { useState } from "react";
import { Download } from "@/components/ui/icons";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Segmented } from "@/components/ui/segmented";
import { opLabel, subtitleOf } from "./labels";
import { clock, requestsDuring, type TraceAction, type TraceModel } from "./traceModel";
import type { TimeWindow } from "./Timeline";

type Tab = "call" | "errors" | "network" | "attachments";

/** A name and its value on one line, hairlines between: what is known about the action is read, not edited. */
const Field = ({ label, children }: { label: string; children: React.ReactNode }) => (
  <div className="grid grid-cols-[7rem_minmax(0,1fr)] gap-3 border-b border-border/60 py-1.5 last:border-b-0"><dt className="text-xs leading-5 text-muted-foreground">{label}</dt><dd className="m-0 min-w-0 break-all font-mono text-xs leading-5">{children}</dd></div>
);
const empty = (text: string) => <p className="m-0 px-4 py-8 text-center text-sm text-muted-foreground">{text}</p>;

/** Under the snapshot, what is known about the selected action: its call, the errors of the Run, the HTTP calls made meanwhile, the pictures and recording, the record as received. */
export function DetailTabs({ model, action, window: stretch, onSelect, picture, recordingUrl }: {
  model: TraceModel;
  action: TraceAction | undefined;
  window: TimeWindow | null;
  onSelect: (index: number) => void;
  picture: (file: string, kind: "album" | "raw") => string;
  recordingUrl: string;
}) {
  const [tab, setTab] = useState<Tab>("call");
  const errors = model.actions.filter((item) => !item.ok || item.error);
  const requests = requestsDuring(model, action, stretch);
  const pictures = model.actions.filter((item) => item.capture);
  const options = [
    { value: "call" as const, label: t("호출") },
    { value: "errors" as const, label: t("오류"), count: errors.length },
    { value: "network" as const, label: t("네트워크"), count: requests.length },
    { value: "attachments" as const, label: t("첨부"), count: pictures.length + (recordingUrl ? 1 : 0) },
  ];

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex shrink-0 items-center border-b border-border px-2 py-1.5">
        <Segmented size="sm" role="tablist" label={t("액션 상세")} value={tab} onChange={setTab} options={options} />
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {tab === "call" && (action ? (
          <div className="p-4"><dl className="m-0 max-w-3xl">
            <Field label={t("동작")}>{opLabel(action.op)}</Field>
            <Field label={t("시작")}>{clock(action.start)}</Field>
            <Field label={t("다음까지")}>{clock(Math.max(0, action.end - action.start))}</Field>
            <Field label={t("대상")}>{subtitleOf(action) || "—"}</Field>
            <Field label="URL">{action.url || "—"}</Field>
            <Field label={t("결과")}>{action.ok ? t("완료") : t("실패")}</Field>
            {action.viewport && <Field label={t("뷰포트")}>{`${action.viewport.width} × ${action.viewport.height}`}</Field>}
            {action.box && <Field label={t("클릭 위치")}>{`x ${Math.round(action.box.x)}, y ${Math.round(action.box.y)} (${Math.round(action.box.width)} × ${Math.round(action.box.height)})`}</Field>}
            {action.error && <div className="grid grid-cols-[7rem_minmax(0,1fr)] gap-3 border-b border-border/60 py-1.5"><dt className="text-xs leading-5 text-muted-foreground">{t("오류")}</dt><dd className="m-0 break-words text-sm text-destructive">{action.error}</dd></div>}
          </dl>
          <details className="mt-3 max-w-3xl"><summary className="cursor-pointer text-xs text-muted-foreground">{t("받은 그대로 보기")}</summary><pre className="m-0 mt-2 overflow-x-auto rounded-md border border-border bg-muted/40 p-3 font-mono text-xs leading-relaxed text-muted-foreground">{JSON.stringify(action, null, 2)}</pre></details></div>
        ) : empty(t("액션을 선택하면 상세가 표시됩니다.")))}
        {tab === "errors" && (errors.length === 0 ? empty(t("오류가 없습니다.")) : (
          <ul className="m-0 list-none divide-y divide-border p-0">
            {errors.map((item) => (
              <li key={item.index}>
                <button type="button" onClick={() => onSelect(item.index)} className="flex w-full items-baseline gap-3 border-0 bg-transparent px-4 py-2 text-left shadow-none hover:bg-accent/60">
                  <span className="shrink-0 font-mono text-xs tabular-nums text-muted-foreground">{clock(item.start)}</span>
                  <span className="shrink-0 text-sm font-medium">{opLabel(item.op)}</span>
                  <span className="min-w-0 flex-1 truncate text-sm text-destructive">{item.error || t("실패")}</span>
                </button>
              </li>
            ))}
          </ul>
        ))}
        {tab === "network" && (requests.length === 0 ? empty(t("이 구간에 기록된 HTTP 요청이 없습니다.")) : (
          <table className="w-full border-collapse text-sm">
            <thead><tr className="border-b border-border text-left text-xs text-muted-foreground"><th className="px-4 py-1.5 font-medium">{t("시간")}</th><th className="px-2 py-1.5 font-medium">{t("메서드")}</th><th className="px-2 py-1.5 font-medium">{t("경로")}</th><th className="px-2 py-1.5 font-medium">{t("상태")}</th><th className="px-4 py-1.5 font-medium">{t("판정")}</th></tr></thead>
            <tbody>
              {requests.map((request) => (
                <tr key={request.seq} className="border-b border-border/60">
                  <td className="whitespace-nowrap px-4 py-1.5 font-mono text-xs tabular-nums text-muted-foreground">{request.start < 0 ? `−${clock(-request.start)}` : clock(request.start)}</td>
                  <td className="px-2 py-1.5 font-mono text-xs">{request.method}</td>
                  <td className="max-w-0 truncate px-2 py-1.5 font-mono text-xs" title={request.path}>{request.path}</td>
                  <td className={cn("px-2 py-1.5 font-mono text-xs tabular-nums", request.status != null && request.status >= 400 && "text-destructive")}>{request.status ?? "—"}</td>
                  <td className={cn("px-4 py-1.5 text-xs", request.decision === "blocked" && "text-destructive")} title={request.reason}>{request.decision ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ))}
        {tab === "attachments" && (pictures.length === 0 && !recordingUrl ? empty(t("첨부된 파일이 없습니다.")) : (
          <div className="grid grid-cols-[repeat(auto-fill,minmax(180px,1fr))] gap-3 p-4">
            {recordingUrl && <a href={recordingUrl} download className="flex flex-col items-center justify-center gap-1 rounded-lg border border-border bg-card p-4 text-sm font-medium text-primary no-underline hover:bg-accent/60"><Download className="size-5" aria-hidden />{t("녹화 영상")}</a>}
            {pictures.map((item) => (
              <figure key={item.index} className="m-0 overflow-hidden rounded-lg border border-border bg-card">
                <a href={picture(item.capture as string, "album")} target="_blank" rel="noreferrer"><img src={picture(item.capture as string, "album")} alt={item.caption ?? ""} className="block aspect-video w-full bg-background object-cover object-top" /></a>
                <figcaption className="flex items-center gap-2 px-2 py-1.5 text-xs"><span className="min-w-0 flex-1 truncate">{opLabel(item.op)} · {item.caption ?? subtitleOf(item)}</span><a href={picture(item.capture as string, "album")} download aria-label={t("다운로드")} className="text-muted-foreground hover:text-foreground"><Download className="size-3.5" /></a></figcaption>
              </figure>
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}
