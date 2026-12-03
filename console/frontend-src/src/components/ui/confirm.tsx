import { useEffect, useState } from "react";
import { t } from "@/i18n";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "./alert-dialog";

export type ConfirmOptions = {
  title: string;
  description?: string;
  confirmLabel?: string;
  cancelLabel?: string;
  /** Styles the confirm button as destructive (deletes, discards). */
  destructive?: boolean;
};

type Pending = ConfirmOptions & { resolve: (ok: boolean) => void };

let enqueue: ((pending: Pending) => void) | null = null;
/** Questions asked before the host is on the page: they wait for it, so the browser's own dialog is never used. */
const waiting: Pending[] = [];

/** Promise-based replacement for window.confirm. Needs <ConfirmHost /> mounted once; a question asked earlier is shown as soon as it is. */
export function confirm(options: ConfirmOptions): Promise<boolean> {
  return new Promise((resolve) => {
    const pending = { ...options, resolve };
    if (enqueue) enqueue(pending);
    else waiting.push(pending);
  });
}

export function ConfirmHost() {
  const [queue, setQueue] = useState<Pending[]>([]);
  useEffect(() => {
    enqueue = (pending) => setQueue((items) => [...items, pending]);
    waiting.splice(0).forEach((pending) => enqueue?.(pending));
    return () => { enqueue = null; };
  }, []);
  const current = queue[0];
  // Pressing the action answers and then the dialog closes, which asks again: only the first answer counts.
  const settle = (ok: boolean) => {
    if (!current) return;
    current.resolve(ok);
    setQueue((items) => (items[0] === current ? items.slice(1) : items));
  };
  return (
    <AlertDialog open={Boolean(current)} onOpenChange={(open) => { if (!open) settle(false); }}>
      {current && (
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{current.title}</AlertDialogTitle>
            {current.description && <AlertDialogDescription>{current.description}</AlertDialogDescription>}
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{current.cancelLabel ?? t("취소")}</AlertDialogCancel>
            <AlertDialogAction variant={current.destructive ? "destructive" : "default"} onClick={() => settle(true)}>{current.confirmLabel ?? t("확인")}</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      )}
    </AlertDialog>
  );
}
