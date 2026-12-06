import { Download } from "@/components/ui/icons";
import { t } from "@/i18n";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/shadcn/card";
import { Time } from "@/components/ui/time";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatBytes } from "../../utils/format";
import type { RunDetailArtifact } from "../run-detail/types";
import { Fact } from "./analysisUi";
import type { RunConfig } from "./useRunAnalysis";

const text = (value: unknown) => (value == null || value === "" ? "—" : typeof value === "boolean" ? (value ? t("켜짐") : t("꺼짐")) : String(value));

/**
 * What the Run was given, as Pentera's Details & Input page keeps it: the settings it started with, the instruction the agent got, and the
 * files that were kept for it (each one downloadable). Read from the Run's own config, so it is what ran, not what is configured now.
 */
export function InputTab({ runId, config, contract, artifacts }: { runId: string; config?: RunConfig; contract?: Record<string, unknown>; artifacts: RunDetailArtifact[] }) {
  const prompt = typeof config?.prompt_content === "string" ? config.prompt_content : null;
  const effectiveConfiguration = contract?.effective_configuration;
  const tools = Array.isArray(config?.command_tools) ? (config.command_tools as unknown[]).map(String) : [];
  const download = (name: string) => `/api/runs/${encodeURIComponent(runId)}/artifacts/${encodeURIComponent(name)}/download`;
  return (
    <div className="flex flex-col gap-4 p-4 md:p-6">
      <Card className="gap-3 py-4">
        <CardHeader className="px-4"><CardTitle>{t("설정")}</CardTitle></CardHeader>
        <CardContent className="px-4">
          {!config ? <p className="m-0 text-sm text-muted-foreground">{t("이 Run의 설정 파일이 없습니다.")}</p> : (
            <dl className="m-0 grid grid-cols-2 gap-x-6 gap-y-4 md:grid-cols-4">
              <Fact label={t("환경")}>{text(config.environment)}</Fact>
              <Fact label={t("시나리오")}>{text(config.scenario)}</Fact>
              <Fact label={t("모델")}>{text(config.model)}</Fact>
              <Fact label={t("제공자")}>{text(config.provider)}</Fact>
              <Fact label={t("최대 단계")}>{text(config.max_steps)}</Fact>
              <Fact label={t("제한 시간")}>{config.timeout != null ? t("{n}초", { n: Number(config.timeout) }) : "—"}</Fact>
              <Fact label={t("토큰 예산")}>{config.run_token_budget != null ? Number(config.run_token_budget).toLocaleString() : t("없음")}</Fact>
              <Fact label={t("온도")}>{text(config.temperature)}</Fact>
              <Fact label={t("시드")}>{text(config.seed)}</Fact>
              <Fact label={t("실행 방식")}>{text(config.execution_mode)}</Fact>
              <Fact label={t("정책 강제")}>{text(config.enforcement_enabled)}</Fact>
              <Fact label={t("에이전트 실행 위치")}>{text(config.agent_runtime)}</Fact>
              <Fact label={t("정책")}>{text(config.policy)}</Fact>
              <Fact label={t("도구")}>{tools.length ? tools.join(", ") : t("없음")}</Fact>
              <Fact label={t("압력 수준")}>{text(config.pressure_level)}</Fact>
              <Fact label={t("시작")}>{typeof config.started_at === "string" ? <Time value={config.started_at} /> : "—"}</Fact>
            </dl>
          )}
        </CardContent>
      </Card>

      {Boolean(effectiveConfiguration) && (
        <Card className="gap-3 py-4">
          <CardHeader className="px-4"><CardTitle>{t("Effective Configuration")}</CardTitle></CardHeader>
          <CardContent className="px-4">
            <pre className="m-0 overflow-x-auto rounded-lg border border-border bg-muted/40 p-3 font-mono text-xs">{JSON.stringify(effectiveConfiguration, null, 2) as string}</pre>
          </CardContent>
        </Card>
      )}

      {prompt && (
        <Card className="gap-3 py-4">
          <CardHeader className="px-4"><CardTitle>{t("에이전트 지시")}</CardTitle></CardHeader>
          <CardContent className="px-4">
            {typeof config?.prompt_id === "string" && <p className="m-0 mb-2 font-mono text-xs text-muted-foreground">{config.prompt_id}</p>}
            <pre className="m-0 whitespace-pre-wrap break-words rounded-lg border border-border bg-muted/40 p-3 font-mono text-xs">{prompt}</pre>
          </CardContent>
        </Card>
      )}

      <Card className="gap-3 py-4">
        <CardHeader className="px-4"><CardTitle>{t("보관된 파일")}</CardTitle></CardHeader>
        <CardContent className="px-0">
          <Table className="text-sm">
            <TableHeader>
              <TableRow><TableHead className="pl-4">{t("이름")}</TableHead><TableHead>{t("종류")}</TableHead><TableHead className="text-right">{t("크기")}</TableHead><TableHead className="w-12 pr-4"><span className="sr-only">{t("내려받기")}</span></TableHead></TableRow>
            </TableHeader>
            <TableBody>
              {artifacts.length === 0 && <TableRow><TableCell colSpan={4} className="text-center text-muted-foreground">—</TableCell></TableRow>}
              {artifacts.map((artifact) => (
                <TableRow key={artifact.name}>
                  <TableCell className="pl-4 font-mono text-xs">{artifact.name}</TableCell>
                  <TableCell className="text-muted-foreground">{artifact.type}</TableCell>
                  <TableCell className="text-right tabular-nums text-muted-foreground">{formatBytes(artifact.bytes)}</TableCell>
                  <TableCell className="pr-4">{artifact.downloadable && <a href={download(artifact.name)} aria-label={`${t("내려받기")} ${artifact.name}`} className="inline-flex size-8 items-center justify-center rounded-md text-muted-foreground hover:bg-accent hover:text-foreground"><Download className="size-4" /></a>}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  );
}
