import { useEffect, useRef, useState } from "react";
import { CheckCircle2, Loader2, XCircle } from "@/components/ui/icons";
import { t } from "@/i18n";
import { Button } from "@/components/ui/button";
import { api } from "../../api/client";

type Result = { reachable: boolean; reason: string; latency_ms: number | null };

/** A deliberate dial of the declared address (`POST /api/environments/test-connection`), so someone registering or
 * editing a target can tell — before ever starting a Run — whether it answers, refuses, or the path to it is dead. */
export function ConnectionTest({ address, assetType = "web-app", disabled, inline = false }: { address: string; assetType?: string; disabled?: boolean; /** The button joins the row of the field it sits in, and the result takes a line of its own below the row. */ inline?: boolean }) {
  const [testing, setTesting] = useState(false);
  const [result, setResult] = useState<Result | null>(null);
  const testedAddress = useRef<string | null>(null);

  // The address moved on since the last test: that result no longer speaks to what is in the field now.
  useEffect(() => {
    if (testedAddress.current !== null && testedAddress.current !== address.trim()) {
      setResult(null);
      testedAddress.current = null;
    }
  }, [address]);

  const run = async () => {
    const trimmed = address.trim();
    if (!trimmed || testing) return;
    setTesting(true);
    try {
      const outcome = await api.testEnvironmentConnection(trimmed, assetType);
      setResult(outcome);
      testedAddress.current = trimmed;
    } catch {
      setResult({ reachable: false, reason: t("연결 테스트를 실행하지 못했습니다."), latency_ms: null });
      testedAddress.current = trimmed;
    } finally {
      setTesting(false);
    }
  };

  return (
    <div className={inline ? "contents" : "flex flex-col gap-1.5"}>
      <Button type="button" variant="outline" size="sm" className={inline ? "shrink-0" : "self-start"} disabled={disabled || !address.trim() || testing} onClick={() => void run()}>
        {testing ? <Loader2 className="size-3.5 animate-spin" /> : null}
        {t(assetType === "mobile-device" ? "모바일 등록 확인" : assetType === "mobile-application" ? "승인 앱 확인" : "연결 테스트")}
      </Button>
      {result && (
        <p role="status" className={`m-0 flex items-center gap-1.5 text-xs ${inline ? "basis-full " : ""}${result.reachable ? "text-muted-foreground" : "text-destructive"}`}>
          {result.reachable ? <CheckCircle2 className="size-3.5 shrink-0" /> : <XCircle className="size-3.5 shrink-0" />}
          <span>{result.reason}{result.latency_ms != null ? ` (${result.latency_ms}ms)` : ""}</span>
        </p>
      )}
    </div>
  );
}
