import { t } from "@/i18n";
import { cn } from "@/lib/utils";

type ThoughtAction = { action_id: string; seq: number; thought?: string };

export function LiveThought({
  actions,
  terminal,
  compact = false,
}: {
  actions: ThoughtAction[];
  terminal?: boolean;
  compact?: boolean;
}) {
  const [latest, ...rest] = [...actions]
    .filter((action) => action.thought)
    .sort((left, right) => right.seq - left.seq);
  const trail = rest.slice(0, 2);
  const isStatic = terminal || compact;
  return (
    <div className="flex flex-col gap-2 rounded-lg border border-border bg-secondary/40 p-3">
      <span className="flex items-center gap-2 text-xs font-mediumr text-muted-foreground">
        <i className={cn("size-2 rounded-full", isStatic ? "bg-muted-foreground/60" : "animate-pulse bg-primary")} />
        {isStatic ? t("마지막 활동") : t("지금 생각 중")}
      </span>
      {latest ? (
        <>
          <p className="m-0 text-sm leading-relaxed">“{latest.thought}”</p>
          {!compact && trail.length > 0 && (
            <ul className="m-0 flex list-disc flex-col gap-1 pl-5 text-xs text-muted-foreground">{trail.map((action) => <li key={action.action_id}>{action.thought}</li>)}</ul>
          )}
        </>
      ) : (
        <p className="m-0 text-sm text-muted-foreground">{compact ? t("기록된 활동이 없습니다.") : t("아직 기록된 추론이 없습니다.")}</p>
      )}
    </div>
  );
}
