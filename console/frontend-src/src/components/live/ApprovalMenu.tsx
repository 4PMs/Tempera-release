import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Check, ShieldAlert, ShieldCheck } from "@/components/ui/icons";
import { Popover } from "@/components/ui/popover";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { api } from "../../api/client";

type Control = { supported: boolean; aitl: boolean; ended: boolean };

const MODES = [
  { auto: false, icon: ShieldAlert, title: "직접 승인", effect: "모든 행동을 사람이 승인합니다" },
  { auto: true, icon: ShieldCheck, title: "자동 승인", effect: "AI가 먼저 판정하고, 위험하거나 불확실한 행동만 물어봅니다" },
] as const;

/**
 * Who goes first on the approvals a Run raises, chosen from the box the instructions are typed in: a person for every one, or the AI judge,
 * with a person still deciding what it is unsure of or what could break the RoE. Shown only for a Run the server can switch, and not once it has ended.
 */
export function ApprovalMenu({ runId }: { runId: string }) {
  const [control, setControl] = useState<Control | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setControl(null);
    let active = true;
    const load = () => void api.getRunControl(runId)
      .then((value: { supported?: boolean; aitl?: boolean; status?: string }) => { if (active) setControl({ supported: Boolean(value.supported), aitl: Boolean(value.aitl), ended: ["completed", "failed", "stopped"].includes(String(value.status)) }); })
      .catch(() => { if (active) setControl(null); });
    load();
    const timer = window.setInterval(load, 3000);
    return () => { active = false; window.clearInterval(timer); };
  }, [runId]);

  if (!control?.supported) return null;
  const choose = async (auto: boolean, close: () => void) => {
    close();
    if (busy || auto === control.aitl) return;
    setBusy(true);
    try {
      const next = await api.setRunAitl(runId, auto);
      setControl({ ...control, aitl: Boolean(next.aitl) });
    } catch (reason) {
      toast.error(reason instanceof Error ? reason.message : t("요청 실패"));
    } finally {
      setBusy(false);
    }
  };
  const label = control.aitl ? t("자동 승인") : t("직접 승인");
  return (
    <Popover align="start" side="bottom" className="w-80" trigger={({ open, toggle }) => (
      <button type="button" aria-haspopup="menu" aria-expanded={open} aria-label={`${t("승인 방식")}: ${label}`} title={`${t("승인 방식")}: ${label}`} disabled={control.ended} onClick={toggle}
        className={cn("inline-flex h-8 shrink-0 items-center gap-1.5 rounded-lg border-0 px-2 text-xs font-medium shadow-none transition-colors disabled:cursor-not-allowed disabled:opacity-55", control.aitl ? "bg-primary/10 text-primary hover:bg-primary/15" : "bg-transparent text-muted-foreground hover:bg-accent hover:text-foreground")}>
        <ShieldCheck className="size-4" aria-hidden />{label}
      </button>
    )}>
      {(close) => (
        <div role="menu" aria-label={t("승인 방식")}>
          <p className="m-0 px-2.5 pb-1.5 pt-1 text-xs text-muted-foreground">{t("승인은 어떻게 처리할까요?")}</p>
          {MODES.map((mode) => {
            const on = mode.auto === control.aitl;
            const Icon = mode.icon;
            return (
              <button key={mode.title} type="button" role="menuitemradio" aria-checked={on} onClick={() => void choose(mode.auto, close)}
                className="flex w-full items-start gap-3 rounded-md border-0 bg-transparent px-2.5 py-2 text-left shadow-none transition-colors hover:bg-accent">
                <Icon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-medium">{t(mode.title)}</span>
                  <span className="block text-xs leading-snug text-muted-foreground">{t(mode.effect)}</span>
                </span>
                {on && <Check className="mt-0.5 size-4 shrink-0" aria-hidden />}
              </button>
            );
          })}
        </div>
      )}
    </Popover>
  );
}
