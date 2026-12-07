import { t } from "@/i18n";
import { Panel } from "@/components/ui/panel";
import { Skeleton } from "@/components/ui/skeleton";
import { Button, Message } from "@/components/ui/kit";
import { Blankslate } from "@/components/ui/blankslate";

/**
 * What a widget shows before it has data, on its own: its title stays, and the body is a skeleton while it loads (the shape of the real
 * content, so nothing jumps) or an error that says what failed, what to check and offers the retry. One widget failing leaves the rest of the home as it is.
 */
export function WidgetPending({ title, className, failed, onRetry, height = "h-56", rows }: { title: string; className?: string; failed?: boolean; onRetry?: () => void; height?: string; /** For a list: the number of rows to draw, each with its two lines and its figure, under a header line. */ rows?: number }) {
  return (
    <Panel title={title} className={className}>
      {failed ? <WidgetError onRetry={onRetry} /> : rows ? (
        <div aria-busy="true">
          <div className="flex items-center justify-between border-b border-border pb-2"><Skeleton className="h-3 w-16" /><Skeleton className="h-3 w-24" /></div>
          {Array.from({ length: rows }, (_, index) => (
            <div key={index} className="flex min-h-12 items-center justify-between gap-6 border-t border-border py-2 first:border-t-0">
              <div className="flex flex-1 flex-col gap-1.5"><Skeleton className="h-3 w-24" /><Skeleton className="h-3 w-3/4 max-w-72" /></div>
              <Skeleton className="h-3 w-24" />
            </div>
          ))}
        </div>
      ) : <Skeleton className={`${height} w-full`} aria-busy="true" />}
    </Panel>
  );
}

/** The error of one widget: the cause in words, the first thing to check, and a way to try again. */
export function WidgetError({ onRetry }: { onRetry?: () => void }) {
  return (
    <Message type="error">
      <span className="flex flex-wrap items-center justify-between gap-3">
        <span>{t("집계를 불러오지 못했습니다. 서버 연결을 확인한 뒤 다시 시도하세요.")}</span>
        {onRetry && <Button appearance="subtle" label={t("다시 시도")} onClick={onRetry} />}
      </span>
    </Message>
  );
}

/** A panel with no Runs yet: every overview panel says it the same way, a title, one line on what will appear, and the way to start. `tall` for the panels that stand 360px high. */
export function NoRuns({ title, description, onStart, tall = false }: { title: string; description: string; onStart?: () => void; tall?: boolean }) {
  return <Blankslate tall={tall} title={title} description={description} primary={onStart && <Button label={t("팬테스팅 시작")} onClick={onStart} />} />;
}
