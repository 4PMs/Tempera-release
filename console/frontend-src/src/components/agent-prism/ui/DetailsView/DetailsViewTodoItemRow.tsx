import { msg, t } from "@/i18n";
import type {
  TraceTodo,
  TraceTodoStatus,
} from "@/components/agent-prism/types";
import type { ReactElement } from "react";

import cn from "classnames";

import { DetailsViewTodoStatusIcon } from "./DetailsViewTodoStatusIcon";

const SCREEN_READER_STATUS_LABELS: Record<TraceTodoStatus, string> = {
  completed: msg("완료"),
  in_progress: msg("진행 중"),
  pending: msg("대기"),
};

/**
 * One todo. Status is otherwise shown only by icon, color and strike-through,
 * so the row also carries it as text for screen readers.
 */
export function DetailsViewTodoItemRow({
  todo,
}: Readonly<{
  todo: Readonly<TraceTodo>;
}>): ReactElement {
  const isCompleted = todo.status === "completed";
  const isInProgress = todo.status === "in_progress";

  return (
    <div
      className={cn(
        "flex items-start gap-2 rounded-md px-2 py-1.5",
        isInProgress && "bg-agentprism-pending-muted/30",
      )}
    >
      <DetailsViewTodoStatusIcon status={todo.status} />
      <span
        className={cn(
          "min-w-0 break-words text-sm",
          isCompleted && "text-agentprism-muted-foreground line-through",
          isInProgress &&
            "text-agentprism-pending-muted-foreground font-medium",
          !isCompleted && !isInProgress && "text-agentprism-foreground",
        )}
      >
        <span className="sr-only">
          {SCREEN_READER_STATUS_LABELS[todo.status]}:{" "}
        </span>
        {todo.title}
      </span>
    </div>
  );
}
