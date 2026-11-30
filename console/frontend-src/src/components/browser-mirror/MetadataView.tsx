import { t } from "@/i18n";
import { formatUtc } from "../../utils/format";
import { clock, type TraceModel } from "./traceModel";

const Group = ({ title, rows }: { title: string; rows: [string, string][] }) => (
  <section className="border-b border-border px-3 py-3 last:border-b-0">
    <h3 className="m-0 mb-2 text-xs font-semibold text-muted-foreground">{title}</h3>
    <dl className="m-0 grid gap-1.5">
      {rows.map(([label, value]) => <div key={label} className="flex gap-2 text-sm"><dt className="shrink-0 text-muted-foreground">{label}</dt><dd className="m-0 min-w-0 break-all font-mono text-xs leading-5">{value}</dd></div>)}
    </dl>
  </section>
);

/** The recording as the trace viewer's metadata tab lays it out: when, in what browser window, how much. */
export function MetadataView({ model, duration }: { model: TraceModel; duration: number }) {
  return (
    <div className="min-h-0 flex-1 overflow-y-auto">
      <Group title={t("시간")} rows={[[t("시작"), model.origin ? formatUtc(model.origin) : "—"], [t("길이"), clock(duration || model.span)]]} />
      <Group title={t("브라우저")} rows={[[t("뷰포트"), model.viewport ? `${model.viewport.width} × ${model.viewport.height}` : "—"], [t("첫 주소"), model.actions[0]?.url ?? "—"]]} />
      <Group title={t("개수")} rows={[[t("액션"), String(model.actions.length)], [t("HTTP 요청"), String(model.requests.length)], [t("캡처"), String(model.captures)], ["Canary", String(model.actions.filter((action) => action.canary).length)]]} />
    </div>
  );
}
