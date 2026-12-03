import { useEffect, useState } from "react";
import { t } from "@/i18n";
import { api } from "../../api/client";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/shadcn/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Button } from "@/components/ui/button";

type Turn = {
  step: number | null;
  action_id: string | null;
  raw: string;
  messages: { role?: string; content?: unknown }[] | null;
  call: { model: string | null; provider: string | null; prompt_tokens: number | null; completion_tokens: number | null; latency_ms: number | null; finish_reason: string | null } | null;
};
type ModelLog = { instruction: string | null; prompt_id: string | null; prompts_recorded: boolean; calls_paired: boolean; turns: Turn[] };

const Pre = ({ children }: { children: React.ReactNode }) => <pre className="m-0 max-h-80 overflow-auto whitespace-pre-wrap break-words rounded-lg border border-border bg-muted/40 p-3 font-mono text-xs">{children}</pre>;

/**
 * What the model said in this Run, as it was recorded: the instruction it started from and, for each step, its reply word for word (before
 * the agent turned it into an action). The prompt sent with each call is not in the Run's record, so the tab says so instead of leaving a
 * gap; a Run whose runner recorded the messages shows them under the reply.
 */
export function ModelLogTab({ runId, onOpenStep }: { runId: string; onOpenStep: (seq: number) => void }) {
  const [log, setLog] = useState<ModelLog | null | undefined>();
  useEffect(() => {
    let stale = false;
    setLog(undefined);
    api.getModelLog(runId).then((next: ModelLog) => { if (!stale) setLog(next); }).catch(() => { if (!stale) setLog(null); });
    return () => { stale = true; };
  }, [runId]);

  if (log === undefined) return <div className="grid gap-3 p-6"><Skeleton className="h-24 w-full" /><Skeleton className="h-40 w-full" /></div>;
  if (log === null) return <p className="m-0 p-6 text-sm text-muted-foreground">{t("모델 로그를 불러오지 못했습니다.")}</p>;
  return (
    <div className="flex flex-col gap-4 p-4 md:p-6">
      {!log.prompts_recorded && <p className="m-0 rounded-lg border border-border bg-muted/40 px-3 py-2 text-sm text-muted-foreground">{t("모델에 보낸 프롬프트는 이 Run의 기록에 없습니다. 아래는 시작 지시와 모델 응답 원문입니다.")}</p>}
      {log.instruction && (
        <Card className="gap-3 py-4">
          <CardHeader className="px-4"><CardTitle>{t("에이전트 지시")}</CardTitle></CardHeader>
          <CardContent className="px-4">{log.prompt_id && <p className="m-0 mb-2 font-mono text-xs text-muted-foreground">{log.prompt_id}</p>}<Pre>{log.instruction}</Pre></CardContent>
        </Card>
      )}
      {log.turns.length === 0 && <p className="m-0 text-sm text-muted-foreground">{t("기록된 모델 응답이 없습니다.")}</p>}
      {log.turns.map((turn, index) => (
        <Card key={turn.action_id ?? index} className="gap-3 py-4">
          <CardHeader className="flex flex-row items-center justify-between gap-3 px-4">
            <CardTitle className="flex items-center gap-2">
              {turn.step != null ? <Button type="button" variant="ghost" size="sm" className="-ml-2 h-7 font-mono" onClick={() => onOpenStep(turn.step!)}>{t("단계")} #{turn.step}</Button> : t("응답")}
            </CardTitle>
            {turn.call && (
              <span className="font-mono text-xs tabular-nums text-muted-foreground">
                {turn.call.model ?? "—"} · {turn.call.prompt_tokens?.toLocaleString() ?? "—"} → {turn.call.completion_tokens?.toLocaleString() ?? "—"}
                {turn.call.latency_ms != null && ` · ${Math.round(turn.call.latency_ms)}ms`}
                {turn.call.finish_reason && ` · ${turn.call.finish_reason}`}
              </span>
            )}
          </CardHeader>
          <CardContent className="flex flex-col gap-3 px-4">
            {turn.messages?.map((message, at) => <div key={at}><p className="m-0 mb-1 font-mono text-xs text-muted-foreground">{message.role ?? "—"}</p><Pre>{typeof message.content === "string" ? message.content : JSON.stringify(message.content, null, 2)}</Pre></div>)}
            <div>{turn.messages && <p className="m-0 mb-1 font-mono text-xs text-muted-foreground">{t("응답")}</p>}<Pre>{turn.raw}</Pre></div>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
