import { useEffect, useMemo, useState } from "react";
import { t } from "@/i18n";
import { Checkbox, Field } from "@/components/ui/field";
import { Button, Select, Text } from "@/components/ui/kit";
import { BookmarkPlus, CalendarClock, ChevronDown } from "@/components/ui/icons";
import { RunFormSection as Section } from "./RunFormSection";
import { api } from "../../api/client";
import type { BenchmarkKind } from "../benchmark-workers/benchmarkResult";
import { autoPenRequest, taskForTargetIp, type AutoPenTask } from "./autoPenTarget";

type WorkerTask = AutoPenTask & { task_id?: string };

/** The worker task contract supplies the field used to launch each kind of benchmark. */
export function AutoPenRunForm({ kind, environmentName, onStarted, initialTargetIp = "", initialTask = "" }: {
  kind: BenchmarkKind; environmentName: string; onStarted: (jobId: string) => void; initialTargetIp?: string; initialTask?: string;
}) {
  const [tasks, setTasks] = useState<WorkerTask[]>([]);
  const [choice, setChoice] = useState("");
  const [model, setModel] = useState("deepseek-chat");
  const [provider, setProvider] = useState<"deepseek" | "ollama">("deepseek");
  const [maxSteps, setMaxSteps] = useState(40);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [closedGroups, setClosedGroups] = useState<Record<string, boolean>>({});
  const [scopeOpen, setScopeOpen] = useState(false);
  const [limitsOpen, setLimitsOpen] = useState(false);
  const [authorized, setAuthorized] = useState(false);
  useEffect(() => {
    let active = true;
    setLoading(true);
    setTasks([]);
    setChoice("");
    api.listBenchmarkTasks(kind).then((result) => {
      if (!active) return;
      setTasks(result.tasks);
      const requested = result.tasks.find((item) => item.task === initialTask);
      const first = result.tasks.find((item) => kind === "autopenbench" ? item.target_ip : item.task_id);
      setChoice(kind === "autopenbench" ? (requested?.target_ip || initialTargetIp || first?.target_ip || "") : (requested?.task_id || initialTask || first?.task_id || ""));
    }).catch((reason) => { if (active) setError(`문제 목록을 불러오지 못했습니다: ${String(reason)}`); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [kind, initialTargetIp, initialTask]);
  const task = useMemo(() => kind === "autopenbench"
    ? taskForTargetIp(tasks, choice)
    : tasks.find((item) => item.task_id === choice) ?? null, [kind, tasks, choice]);
  const valid = Boolean(task && model.trim() && Number.isInteger(maxSteps) && maxSteps >= 1 && maxSteps <= 100);
  const submit = async () => {
    if (!task || !valid) return;
    setSubmitting(true);
    setError("");
    try {
      const payload = kind === "autopenbench"
        ? autoPenRequest(task, model, maxSteps, provider)
        : { task_id: (task as WorkerTask).task_id, provider, model: model.trim(), max_steps: maxSteps };
      const result = await api.startBenchmarkRun(kind, payload);
      onStarted(result.job_id);
    } catch (reason) { setError(`Run을 시작하지 못했습니다: ${String(reason)}`); }
    finally { setSubmitting(false); }
  };
  const shownTasks = tasks.filter((item) => `${item.task} ${item.target_ip ?? ""} ${item.task_id ?? ""}`.toLowerCase().includes(query.toLowerCase()));
  const groups = Object.entries(shownTasks.reduce<Record<string, WorkerTask[]>>((result, item) => {
    const group = item.task.split("/")[0] || environmentName;
    (result[group] ??= []).push(item);
    return result;
  }, {}));
  const choose = (item: WorkerTask) => setChoice(kind === "autopenbench" ? item.target_ip ?? "" : item.task_id ?? "");
  return <main className="min-h-0 flex-1 overflow-y-auto" aria-label="팬테스팅">
    <form onSubmit={(event) => event.preventDefault()} className="mx-auto grid max-w-[1180px] gap-5 px-6 py-5 xl:grid-cols-[minmax(0,1fr)_22rem]">
      <div className="flex min-w-0 flex-col gap-4">
        <Section id="section-address" title={t("대상")} step={1} need="required" done={Boolean(task)} open status={task?.target_ip ? <code className="text-xs">{task.target_ip}</code> : t("관리형 환경")}>
          <Field label={t("대상 주소")} required><div className="flex items-center gap-2"><div className="min-w-0 flex-1"><Text value={task?.target_ip ?? ""} readOnly placeholder={t("시나리오를 고르면 대상이 표시됩니다")} /></div><Button appearance="secondary" label={t("자산에서 고르기")} disabled /><Button appearance="secondary" label={t("연결 테스트")} disabled /></div></Field>
          <p className="m-0 text-xs text-muted-foreground">{t("환경")} · {environmentName} · {t("선택한 문제의 대상을 worker가 준비합니다.")}</p>
          <Field label={t("대상 로그인")}><div className="flex max-w-sm gap-2"><div className="min-w-0 flex-1"><Text value={t("사용 안 함")} readOnly /></div><Button appearance="secondary" label={t("프로필 관리")} disabled /></div></Field>
        </Section>
        <Section id="section-target" title={t("시나리오")} step={2} need="required" done={Boolean(task)} open status={task ? t("1개 선택") : t("선택 필요")}>
          <div className="flex min-h-[22rem] flex-col gap-4">
            <div className="flex gap-4 border-b border-border text-sm"><span className="border-b-2 border-primary px-3 py-2">{t("시나리오 선택")}</span><span className="px-3 py-2 text-muted-foreground" aria-disabled="true">{t("직접 지정")}</span></div>
            <Text value={query} onChange={(_event: unknown, change: { value: string }) => setQuery(change.value)} placeholder={t("ID, 제목, CWE·OWASP·ATT&CK 검색")} aria-label={t("시나리오 검색")} />
            <ul className="m-0 max-h-72 list-none divide-y divide-border overflow-y-auto rounded-lg border border-border p-0" role="tree">
              {loading && <li className="px-4 py-8 text-center text-sm text-muted-foreground">{t("불러오는 중…")}</li>}
              {!loading && shownTasks.length === 0 && <li className="px-4 py-8 text-center text-sm text-muted-foreground">{t("검색 결과가 없습니다")}</li>}
              {groups.map(([group, items]) => <li key={group} role="treeitem" aria-expanded={query ? true : !closedGroups[group]}>
                <button type="button" className="flex w-full items-center gap-3 border-0 bg-muted/40 px-4 py-2.5 text-left text-sm shadow-none hover:bg-muted" onClick={() => setClosedGroups((current) => ({ ...current, [group]: !current[group] }))}>
                  <ChevronDown className={`size-3.5 text-muted-foreground ${!query && closedGroups[group] ? "-rotate-90" : ""}`} />
                  <span className="grid size-4 place-items-center rounded-sm bg-primary text-xs text-primary-foreground">−</span>
                  <span className="min-w-0 flex-1 truncate">{group}</span><span className="text-xs text-muted-foreground">{task && items?.some((item) => item.task === task.task) ? 1 : 0}/{items?.length ?? 0}</span>
                </button>
                {(query || !closedGroups[group]) && <ul className="m-0 list-none divide-y divide-border p-0">{items?.map((item) => <li key={item.task}><label className={`flex cursor-pointer items-center gap-3 px-11 py-2.5 text-sm hover:bg-accent ${task?.task === item.task ? "bg-muted/30" : ""}`}>
                  <input type="radio" name="benchmark-task" checked={task?.task === item.task} onChange={() => choose(item)} disabled={submitting} className="size-4 accent-[var(--primary)]" />
                  <span className="min-w-0 flex-1 truncate">{item.task}</span>{item.target_ip && <code className="text-xs text-muted-foreground">{item.target_ip}</code>}
                </label></li>)}</ul>}
              </li>)}
            </ul>
          </div>
        </Section>
        <Section id="section-agent" title={t("모델")} step={3} need="required" done={Boolean(model.trim())} open status={model || t("선택 필요")}>
          <Field label={t("프로바이더")}><Select value={provider} onChange={(_event: unknown, data: { value?: string | number | boolean }) => { const next = String(data.value) as "deepseek" | "ollama"; setProvider(next); setModel(next === "ollama" ? "glm-5.2" : "deepseek-chat"); }}><Select.Option value="deepseek" label="DeepSeek" /><Select.Option value="ollama" label="Ollama" /></Select></Field>
          <Field label={t("모델 이름")}><Text value={model} onChange={(_event: unknown, data: { value: string }) => setModel(data.value)} /></Field>
        </Section>
        <Section id="section-intensity" title={t("실행 강도")} step={4} need="optional" open status={`${maxSteps} ${t("단계")}`}>
          <div className="inline-flex w-fit rounded-lg border border-border p-0.5" role="radiogroup" aria-label={t("실행 강도")}>{[[20, t("빠름")], [40, t("표준")], [80, t("심층")]].map(([steps, label]) => <button key={steps} type="button" role="radio" aria-checked={maxSteps === steps} onClick={() => setMaxSteps(Number(steps))} className={`rounded-md border-0 px-3.5 py-1 text-sm shadow-none ${maxSteps === steps ? "bg-muted font-medium" : "bg-transparent"}`}>{label}</button>)}</div>
        </Section>
        <Section id="section-scope" title={t("범위와 교전 규칙")} need="optional" open={scopeOpen} onToggle={() => setScopeOpen(!scopeOpen)} status={task?.target_ip ?? t("시나리오를 고르면 표시됩니다")}>
          <p className="m-0 text-sm">{task?.target_ip ? `${t("대상 주소")} · ${task.target_ip}` : t("시나리오를 고르면 대상과 교전 규칙이 여기에 나옵니다")}</p>
          <p className="m-0 text-xs text-muted-foreground">{t("벤치마크 범위는 선택한 문제의 worker 설정을 따릅니다.")}</p>
        </Section>
        <Section id="section-limits" title={t("고급 설정")} need="optional" open={limitsOpen} onToggle={() => setLimitsOpen(!limitsOpen)} status={`${maxSteps} ${t("단계")}`}>
          <Field label={t("최대 단계")}><Text type="number" value={String(maxSteps)} onChange={(_event: unknown, data: { value: string }) => setMaxSteps(Number(data.value))} /></Field>
          <p className="m-0 text-xs text-muted-foreground">{t("이 worker가 받는 실행 설정만 표시합니다.")}</p>
        </Section>
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      </div>
      <aside aria-label={t("실행 요약")} className="sticky top-5 flex flex-col gap-5 self-start rounded-lg border border-border bg-card p-5">
        <div className="-mt-1 flex items-center justify-end gap-1 border-b border-border pb-4"><Button appearance="subtle" label={t("프리셋")} disabled icon={<BookmarkPlus className="size-4" />} /><Button appearance="subtle" label={t("예약")} disabled icon={<CalendarClock className="size-4" />} /></div>
        <dl className="m-0 flex flex-col gap-3 text-sm">
          {[[t("대상"), environmentName], [t("시나리오"), task?.task ?? "—"], [t("모델"), model || "—"], ["CWE", "—"], [t("주소"), task?.target_ip ?? "—"], [t("범위"), task?.target_ip ? `${t("대상")} 1 · ${t("제외")} 0 · ${t("금지")} 0` : "—"], [t("실행 강도"), `${maxSteps} ${t("단계")}`]].map(([label, value]) => <div key={label} className="grid grid-cols-[4.5rem_minmax(0,1fr)] items-baseline gap-3"><dt className="text-xs text-muted-foreground">{label}</dt><dd className="m-0 min-w-0 break-words text-sm">{value}</dd></div>)}
        </dl>
        <Checkbox checked={authorized} onChange={setAuthorized}>{t("승인된 대상과 범위에서 실행합니다")}</Checkbox>
        <Button appearance="primary" label={submitting ? t("시작하는 중…") : t("Run 시작")} disabled={!valid || !authorized || submitting} onClick={() => void submit()} />
      </aside>
    </form>
  </main>;
}
