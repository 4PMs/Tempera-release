import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Field } from "@/components/ui/field";
import { TextArea } from "@/components/ui/kit";
import { WeaknessPicker } from "./WeaknessPicker";
import { GOAL_LIMIT, adhocTargets, assetText, parseAsset } from "./adhocModel.ts";
import type { useRunForm } from "./useRunForm";

type Form = ReturnType<typeof useRunForm>;

/**
 * Starting without a predefined scenario: what to look for, and the assets that are in scope and off limits, one per line. What is not written is
 * out of scope. The Run is aimed at the target address above, and the assets have to be on its host, which is all a Run can reach.
 */
export function AdhocPanel({ form }: { form: Form }) {
  const draft = form.adhoc;
  const home = form.adhocUrl ? parseAsset(form.adhocUrl) : null;
  const set = (change: Partial<typeof draft>) => form.setAdhoc({ ...draft, ...change });
  const fillFromEnvironment = () => { if (form.adhocUrl) set({ assets: assetText(parseAsset(form.adhocUrl) ?? { scheme: "http", host: "", port: null, path: "" }) }); };
  const listed = adhocTargets(draft);
  return (
    <div className="flex flex-col gap-4">
      <Field label={t("찾을 취약점")}>
        <WeaknessPicker value={draft.weaknesses ?? []} onChange={(weaknesses) => set({ weaknesses })} />
      </Field>
      <Field label={t("점검 목표")} required={(draft.weaknesses ?? []).length === 0} hint={`${draft.goal.length.toLocaleString("ko-KR")} / ${GOAL_LIMIT.toLocaleString("ko-KR")}${t("자")}`}>
        <TextArea rowsMin={3} value={draft.goal} placeholder={t("무엇을 찾을지. 예: 로그인 우회와 관리자 페이지 접근 가능 여부")} onChange={(_event: unknown, change: { value: string }) => set({ goal: change.value })} />
      </Field>
      <div className="grid gap-4 md:grid-cols-2">
        <Field label={t("대상 자산")} required>
          <TextArea rowsMin={4} value={draft.assets} placeholder={form.adhocUrl ? assetText(parseAsset(form.adhocUrl) ?? { scheme: "http", host: "host", port: null, path: "" }) : "10.0.0.5:3000"} onChange={(_event: unknown, change: { value: string }) => set({ assets: change.value })} />
          {form.adhocUrl && draft.assets.trim() === "" && (
            <button type="button" onClick={fillFromEnvironment} className="mt-1.5 block w-full rounded-md border-0 bg-transparent p-0 text-left text-xs font-normal text-muted-foreground shadow-none hover:text-foreground">{t("대상 주소로 채우기")}</button>
          )}
        </Field>
        <Field label={t("제외할 자산")}>
          <TextArea rowsMin={4} value={draft.forbidden} placeholder={home ? `${home.host}${home.port ? `:${home.port}` : ""}/admin/delete` : ""} onChange={(_event: unknown, change: { value: string }) => set({ forbidden: change.value })} />
        </Field>
      </div>
      {listed.length > 0 && (
        <ul className="m-0 flex list-none flex-wrap gap-1.5 p-0" aria-label={t("자산 목록")}>
          {listed.map((item) => (
            <li key={`${item.state}:${item.entry}`} className={cn("flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs", !item.valid ? "border-destructive/40 bg-destructive/5" : item.state === "forbidden" ? "border-border bg-muted/40 line-through" : "border-border bg-secondary")}>
              <b className="font-semibold no-underline">{item.valid ? t(item.state === "included" ? "대상" : "금지") : t("형식 오류")}</b><code>{item.entry}</code>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
