import { useEffect, useState } from "react";
import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { api } from "../../api/client";

/**
 * Hands the approvals waiting on a live Run to the AI judge, or takes them back. A person still decides what the judge is unsure of or
 * what could break the RoE; this only says who goes first. Shown only for a Run the server can switch, and not once it has ended.
 */
export function AitlSwitch({ runId }: { runId: string }) {
  const [control, setControl] = useState<{ supported: boolean; aitl: boolean; ended: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    setControl(null); setError("");
    let active = true;
    const load = () => void api.getRunControl(runId)
      .then((value: { supported?: boolean; aitl?: boolean; status?: string }) => { if (active) setControl({ supported: Boolean(value.supported), aitl: Boolean(value.aitl), ended: ["completed", "failed", "stopped"].includes(String(value.status)) }); })
      .catch(() => { if (active) setControl(null); });
    load();
    const timer = window.setInterval(load, 3000);
    return () => { active = false; window.clearInterval(timer); };
  }, [runId]);

  if (!control?.supported) return null;
  const toggle = async () => {
    if (busy) return;
    setBusy(true); setError("");
    try {
      const next = await api.setRunAitl(runId, !control.aitl);
      setControl({ ...control, aitl: Boolean(next.aitl) });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("요청 실패"));
    } finally {
      setBusy(false);
    }
  };
  const title = error || (control.aitl
    ? t("자동 승인 켜짐: AI가 먼저 판정하고, ROE를 어길 수 있거나 불확실한 행동만 사람에게 옵니다.")
    : t("자동 승인 꺼짐: 모든 승인을 사람이 직접 판정합니다."));
  return (
    <button type="button" aria-pressed={control.aitl} disabled={busy || control.ended} title={title} onClick={() => void toggle()}
      className="inline-flex h-8 shrink-0 items-center gap-2 rounded-lg border border-border bg-card px-3 text-[13px] font-medium text-foreground transition-colors hover:bg-accent disabled:cursor-not-allowed disabled:opacity-55 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">
      <i aria-hidden className={cn("size-2 rounded-full border-[1.5px]", control.aitl ? "border-foreground bg-foreground" : "border-muted-foreground")} />
      {t("자동 승인")}
      <span className="font-normal text-muted-foreground">{error ? t("오류") : control.aitl ? t("켜짐") : t("꺼짐")}</span>
    </button>
  );
}
