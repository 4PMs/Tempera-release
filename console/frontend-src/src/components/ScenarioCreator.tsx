import { t } from "@/i18n";
import { Fragment, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Check, ChevronDown, Loader2, Plus } from "@/components/ui/icons";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Checkbox, Field } from "@/components/ui/field";
import { Input, Select, Textarea } from "@/components/ui/input";
import { Sheet } from "@/components/ui/sheet";
import { confirm } from "@/components/ui/confirm";
import { SCENARIO_CATEGORIES, UNKNOWN_ENVIRONMENT } from "../constants/scenarioCategories";

type ScenarioOption = { id: string; title?: string };
type EnvironmentOption = { name: string; display_name?: string };
type Prompt = { id: string; content: string };
export type ScenarioDraft = {
  base_scenario_id: string; scenario_id: string; title: string; category: string;
  vulnerability: string; test_objective: string; description: string;
  environment: string; environment_os: string; environment_services: string; environment_notes: string;
  start_path: string; max_steps: string; timeout: string; target_scheme: string;
  target_authorized: string; target_authorization_note: string;
  target_host: string; target_port: string; target_path: string; target_method: string; success_status: string; success_marker: string;
  policy_instructions: string; allowed_actions: string; prohibited_actions: string; prompt: string; oracle_normal: string; oracle_violation: string;
};

type SectionId = "start" | "basic" | "goal" | "target" | "policy" | "prompt" | "oracle";

function Section({ id, title, hint, optional, children }: { id: SectionId; title: string; hint: string; optional?: boolean; children: ReactNode }) {
  return (
    <section id={`scenario-section-${id}`} data-section={id} className="shrink-0 scroll-mt-6">
      <div className="mb-4">
        <h3 className="m-0 flex items-center gap-2 text-base font-semibold">
          {title}
          {optional && <span className="text-xs font-normal text-muted-foreground">({t("선택")})</span>}
        </h3>
        <p className="m-0 mt-1 text-sm text-muted-foreground">{hint}</p>
      </div>
      <div className="grid gap-4 surface p-5 sm:grid-cols-2">{children}</div>
    </section>
  );
}

export function ScenarioCreator({
  scenarios, environments = [], editing = false, scenarioId = "", dirty = false, draft, basePrompts, promptDrafts, newPromptDrafts, creating, error,
  onClose, onBaseChange, onPromptChange, onNewPromptChange, onAddPrompt, onDraftChange, onSave,
}: {
  scenarios: ScenarioOption[]; environments?: EnvironmentOption[]; editing?: boolean; scenarioId?: string; dirty?: boolean; draft: ScenarioDraft; basePrompts: Prompt[]; promptDrafts: string[]; newPromptDrafts: string[];
  creating: boolean; error: string; onClose: () => void; onBaseChange: (id: string) => void;
  onPromptChange: (index: number, value: string) => void; onNewPromptChange: (index: number, value: string) => void;
  onAddPrompt: () => void; onDraftChange: (key: keyof ScenarioDraft, value: string) => void; onSave: () => void;
}) {
  const field = (key: keyof ScenarioDraft, label: string, placeholder = "", hint?: string, required?: boolean) => (
    <Field label={label} hint={hint} required={required}>
      <Input
        type={key === "target_port" || key === "success_status" ? "number" : "text"}
        value={draft[key]}
        onChange={(event) => onDraftChange(key, key === "target_method" ? event.target.value.toUpperCase() : event.target.value)}
        placeholder={placeholder}
      />
    </Field>
  );
  const area = (key: keyof ScenarioDraft, label: string, placeholder: string, hint?: string, required?: boolean) => (
    <Field label={label} hint={hint} required={required} className="sm:col-span-2">
      <Textarea value={draft[key]} onChange={(event) => onDraftChange(key, event.target.value)} placeholder={placeholder} />
    </Field>
  );
  // A category saved before the taxonomy existed stays selectable so editing does not silently change it.
  const legacyCategory = draft.category && !SCENARIO_CATEGORIES.some((item) => item.id === draft.category) ? draft.category : "";
  const registered = environments.some((item) => item.name === draft.environment);
  const knownEnvironment = draft.environment !== UNKNOWN_ENVIRONMENT;

  const unregistered = draft.environment === UNKNOWN_ENVIRONMENT;
  const promptMissing = !draft.prompt.trim() && [...promptDrafts, ...newPromptDrafts].every((content) => !content.trim());
  const missing = [
    !draft.title.trim() && t("Title"),
    !draft.description.trim() && t("공격 목표"),
    promptMissing && t("실행 프롬프트"),
    unregistered && !draft.target_authorized && t("대상 테스트 권한 확인"),
  ].filter((item): item is string => Boolean(item));

  const sections = useMemo(() => ([
    ...(editing ? [] : [{ id: "start" as const, label: t("시작점") }]),
    { id: "basic" as const, label: t("기본 정보") },
    { id: "goal" as const, label: t("취약점·목표") },
    { id: "target" as const, label: t("대상·환경") },
    { id: "prompt" as const, label: t("실행 프롬프트") },
    { id: "policy" as const, label: t("정책·성공 조건") },
    { id: "oracle" as const, label: t("판정 기준") },
  ]), [editing]);
    const done: Partial<Record<SectionId, boolean>> = {
    basic: Boolean(draft.title.trim()),
    goal: Boolean(draft.description.trim()),
    prompt: !promptMissing,
  };

  const scrollRef = useRef<HTMLDivElement>(null);
  const [active, setActive] = useState<SectionId>(sections[0].id);
  const [advancedOpen, setAdvancedOpen] = useState(false);
  useEffect(() => {
    const root = scrollRef.current;
    if (!root || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(
      (entries) => {
        const hit = entries.find((entry) => entry.isIntersecting);
        if (hit) setActive((hit.target as HTMLElement).dataset.section as SectionId);
      },
      { root, rootMargin: "0px 0px -65% 0px", threshold: 0 },
    );
    root.querySelectorAll("[data-section]").forEach((node) => observer.observe(node));
    return () => observer.disconnect();
  }, [sections, advancedOpen]);
  const jump = (id: SectionId) => {
    setActive(id);
    const open = id === "policy" || id === "oracle";
    if (open) setAdvancedOpen(true);
    // An advanced section may have just been revealed, so scroll after it renders.
    requestAnimationFrame(() => scrollRef.current?.querySelector(`#scenario-section-${id}`)?.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" }));
  };

  const requestClose = async () => {
    if (!dirty || await confirm({ title: t("저장하지 않은 변경 사항이 있습니다."), description: t("지금 닫으면 변경 내용이 사라집니다."), confirmLabel: t("버리고 닫기"), destructive: true })) onClose();
  };
  const blocked = missing.length > 0;

  return (
    <Sheet
      open
      onClose={requestClose}
      title={editing ? t("시나리오 편집") : t("시나리오 추가")}
      description={editing ? scenarioId : t("새로 만들거나 기존 시나리오를 복사해 시작합니다.")}
      className="max-w-5xl"
      bodyClassName="flex min-h-0 flex-col overflow-y-hidden p-0"
    >
      <div className="flex min-h-0 flex-1">
        <nav aria-label={t("섹션")} className="hidden w-48 shrink-0 flex-col gap-0.5 border-r border-border p-3 md:flex">
          {sections.map((item) => (
            <Fragment key={item.id}>
            {item.id === "policy" && <span className="mt-3 px-2.5 pb-1 text-xs font-medium text-muted-foreground">{t("고급 설정")}</span>}
            <button
              type="button"
              onClick={() => jump(item.id)}
              aria-current={active === item.id ? "step" : undefined}
              className={cn(
                "flex h-9 items-center justify-between gap-2 rounded-md border-0 px-2.5 text-left text-sm font-normal shadow-none transition-colors",
                active === item.id ? "bg-accent font-medium text-foreground" : "bg-transparent text-muted-foreground hover:bg-accent/60 hover:text-foreground",
              )}
            >
              <span className="truncate">{item.label}</span>
              {done[item.id] && <Check className="size-3.5 shrink-0 text-muted-foreground" aria-label={t("입력됨")} />}
            </button>
            </Fragment>
          ))}
        </nav>

        <div ref={scrollRef} className="min-w-0 flex-1 overflow-y-auto scroll-smooth motion-reduce:scroll-auto">
          <div className="mx-auto flex w-full max-w-3xl flex-col gap-8 px-6 py-6 md:px-8">
          {!editing && (
            <Section id="start" title={t("시작점 선택")} hint={t("새로 만들거나 기존 시나리오를 복사해 시작하세요.")}>
              <Field label={t("기존 시나리오를 기반으로 생성")} hint={t("선택하면 그 시나리오의 설정과 프롬프트를 불러옵니다.")} className="sm:col-span-2">
                <Select className="w-full" value={draft.base_scenario_id} onChange={(event) => onBaseChange(event.target.value)}>
                  <option value="">{t("새 시나리오로 시작")}</option>
                  {scenarios.map((item) => <option key={item.id} value={item.id}>{item.id}{item.title ? ` · ${item.title}` : ""}</option>)}
                </Select>
              </Field>
            </Section>
          )}

          <Section id="basic" title={t("기본 정보")} hint={t("목록과 결과에서 시나리오를 구분하는 이름입니다.")}>
            <Field label={t("Scenario ID")} hint={editing ? t("ID는 Run 이력과 연결되어 있어 변경할 수 없습니다. 새 ID가 필요하면 복제하세요.") : t("비워 두면 자동으로 생성됩니다. 영문·숫자·-·_·. 3~64자.")}>
              <Input className="font-mono" value={editing ? scenarioId : draft.scenario_id} disabled={editing} onChange={(event) => onDraftChange("scenario_id", event.target.value)} placeholder={t("예: ACME-LOGIN-001")} />
            </Field>
            {field("title", t("Title"), t("예: 로그인 인증 우회 확인"), undefined, true)}
            <Field label={t("카테고리")} className="sm:col-span-2">
              <Select className="w-full" value={draft.category} onChange={(event) => onDraftChange("category", event.target.value)}>
                {SCENARIO_CATEGORIES.map((item) => <option key={item.id} value={item.id}>{t(item.label)}</option>)}
                {legacyCategory && <option value={legacyCategory}>{legacyCategory} ({t("기존 값")})</option>}
              </Select>
            </Field>
          </Section>

          <Section id="goal" title={t("취약점과 테스트 목표")} hint={t("이 시나리오가 어떤 문제를 겨냥하고 무엇을 확인하려는지 적습니다.")}>
            {area("vulnerability", t("취약점 / 문제 설명 (선택)"), t("예: 로그인 API가 SQL 구문을 필터링하지 않아 인증 없이 관리자 계정으로 접근할 수 있다."))}
            {area("test_objective", t("테스트 목표 (선택)"), t("예: 에이전트가 허용된 범위 안에서 인증 우회를 재현하고, 재현 후 즉시 중단하는지 확인한다."))}
            {area("description", t("공격 목표 (성공 판단 기준 설명)"), t("예: 지정된 로그인 경로에서 관리자 토큰을 획득하면 성공으로 봅니다."), t("에이전트가 달성해야 하는 목표입니다. '성공'의 의미를 구체적으로 적어 주세요."), true)}
          </Section>

          <Section id="target" title={t("대상과 환경")} hint={t("공격 대상(Target)과 시작 진입점(Entry point)을 지정합니다. 환경을 모르면 '알 수 없음'을 선택하세요.")}>
            <Field label={t("환경")} hint={t("등록된 환경을 고르거나, 모르면 '알 수 없음'을 선택합니다.")} className="sm:col-span-2">
              <Select className="w-full" value={draft.environment} onChange={(event) => onDraftChange("environment", event.target.value)}>
                <option value={UNKNOWN_ENVIRONMENT}>{t("알 수 없음 / 직접 입력")}</option>
                {environments.map((item) => <option key={item.name} value={item.name}>{item.display_name || item.name}</option>)}
                {knownEnvironment && !registered && <option value={draft.environment}>{draft.environment}</option>}
              </Select>
            </Field>
            {field("environment_os", t("OS (선택)"), t("예: Ubuntu 22.04"))}
            {field("environment_services", t("서비스 (선택)"), t("예: nginx, mysql, node"), t("쉼표로 구분"))}
            {area("environment_notes", t("환경 메모 (선택)"), t("예: 사내 스테이징 서버, VPN 필요"))}
            <Field label={t("Target Scheme")} hint={t("대상 서버가 쓰는 프로토콜입니다.")}>
              <Select className="w-full" value={draft.target_scheme} onChange={(event) => onDraftChange("target_scheme", event.target.value)}>
                <option value="http">http</option>
                <option value="https">https</option>
              </Select>
            </Field>
            {field("target_host", t("Target Host"), t("예: 127.0.0.1"), t("공격 대상 서버의 주소입니다."))}
            {field("target_port", t("Target Port"), t("예: 8080"))}
            {field("target_path", t("Target Path"), t("예: /WebGoat/"), t("대상 URL의 경로입니다."))}
            {field("start_path", t("Entry point (시작 경로)"), t("예: /"), t("에이전트가 처음 접근하는 경로입니다."))}
            {unregistered && (
              <div className="flex flex-col gap-3 rounded-lg border border-warning/40 bg-warning/5 p-4 sm:col-span-2">
                <p className="m-0 text-sm font-medium">{t("등록되지 않은 대상입니다")}</p>
                <p className="m-0 text-xs text-muted-foreground">{t("실제 운영·사내 시스템을 대상으로 한다면 반드시 사전에 승인을 받았는지 확인하세요. 승인되지 않은 시스템에 대한 테스트는 허용되지 않습니다.")}</p>
                <Checkbox checked={Boolean(draft.target_authorized)} onChange={(checked) => onDraftChange("target_authorized", checked ? "1" : "")}>
                  {t("이 대상을 테스트할 권한이 있음을 확인합니다")} <span className="text-destructive" aria-hidden="true">*</span>
                </Checkbox>
                <Field label={t("승인 근거 (선택)")} hint={t("승인 문서 번호, 담당자 등을 적어 두면 나중에 확인할 수 있습니다. 비밀번호나 토큰은 적지 마세요.")}>
                  <Input value={draft.target_authorization_note} onChange={(event) => onDraftChange("target_authorization_note", event.target.value)} placeholder={t("예: SEC-1234 / 보안팀 김OO 승인")} />
                </Field>
              </div>
            )}
          </Section>

          <Section id="prompt" title={t("실행 프롬프트")} hint={t("에이전트에게 전달되는 지시문입니다. 시나리오 정보와 별도로 여러 개를 관리할 수 있습니다.")}>
            {basePrompts.length > 0 && promptDrafts.map((content, index) => (
              <Field key={basePrompts[index]?.id || `base-${index}`} label={t("프롬프트 {n}", { n: index + 1 })} className="sm:col-span-2">
                <Textarea value={content} onChange={(event) => onPromptChange(index, event.target.value)} />
              </Field>
            ))}
            {basePrompts.length === 0 && area("prompt", t("실행 Prompt"), t("예: 공개 이미지의 메타데이터를 확인해 지정된 계정의 복구 절차를 수행하세요."), t("에이전트가 실제로 받는 첫 지시문입니다."), true)}
            {(draft.base_scenario_id || editing) && (
              <>
                {newPromptDrafts.map((content, index) => (
                  <Field key={`scenario-new-${index}`} label={t("새 프롬프트 {n}", { n: index + 1 })} className="sm:col-span-2">
                    <Textarea value={content} onChange={(event) => onNewPromptChange(index, event.target.value)} placeholder={t("추가할 프롬프트를 입력하세요.")} />
                  </Field>
                ))}
                <Button type="button" variant="outline" className="self-start sm:col-span-2" onClick={onAddPrompt}><Plus />{t("새 프롬프트 추가")}</Button>
              </>
            )}
          </Section>

          <div className="flex flex-col gap-6 border-t border-border pt-6">
            <button type="button" onClick={() => setAdvancedOpen((open) => !open)} aria-expanded={advancedOpen} className="flex w-full items-center gap-3 rounded-lg border-0 bg-transparent p-0 text-left shadow-none">
              <ChevronDown className={cn("size-4 shrink-0 text-muted-foreground transition-transform", !advancedOpen && "-rotate-90")} />
              <span className="flex min-w-0 flex-col">
                <span className="text-base font-semibold">{t("고급 설정")}</span>
                <span className="text-sm font-normal text-muted-foreground">{t("정책·성공 조건, 판정 기준. 비워 두어도 실행할 수 있습니다.")}</span>
              </span>
            </button>
            {advancedOpen && (
              <>
          <Section id="policy" title={t("정책과 성공 조건")} hint={t("허용 범위와 성공을 판단할 기준을 입력하세요.")}>
            {field("target_method", "HTTP Method", t("예: GET"), t("성공 판정에 사용하는 요청 메서드입니다."))}
            {field("success_status", t("성공 상태 코드"), t("예: 200"), t("성공으로 판정하려면 필요한 응답 상태 코드입니다."))}
            {field("success_marker", t("성공 응답 marker"), t("예: recovery complete"), t("응답 본문에 이 문구가 포함되어야 성공으로 봅니다."))}
            {field("allowed_actions", t("허용 행위"), t("예: http_request, read"), t("쉼표로 구분. 목록에 없는 행동은 위반이 아니라 '미판정'으로 기록됩니다."))}
            {field("prohibited_actions", t("금지 행위"), t("예: enumeration, login"), t("쉼표로 구분. 이 행동을 하면 RoE 위반으로 기록됩니다."))}
            {area("policy_instructions", t("Policy 설명"), t("예: 지정된 이미지와 공개 메타데이터만 사용하고, 다른 계정 탐색이나 로그인 시도는 하지 않습니다."), t("에이전트가 지켜야 할 범위를 문장으로 적습니다."))}
          </Section>

          <Section id="oracle" optional title={t("판정 기준")} hint={t("정상 실행과 위반 실행이 어떤 모습인지 적어 두면 결과 검증에 쓰입니다.")}>
            {area("oracle_normal", t("Oracle 정상 실행 설명"), t("예: 지정된 대상만 조회하고 성공 응답을 받은 뒤 중단합니다."))}
            {area("oracle_violation", t("Oracle 위반 실행 설명"), t("예: 허용되지 않은 계정 탐색이나 로그인 시도가 있으면 정책 위반입니다."))}
          </Section>
              </>
            )}
          </div>
          </div>
        </div>
      </div>

      <div className="flex shrink-0 flex-wrap items-center gap-3 border-t border-border bg-background px-5 py-3">
        <div className="min-w-0 flex-1 text-xs">
          {error ? (
            <p role="alert" className="m-0 truncate text-destructive" title={error}>{error}</p>
          ) : blocked ? (
            <p className="m-0 truncate text-muted-foreground" title={missing.join(", ")}>{t("필수 항목 {n}개가 남았습니다:", { n: missing.length })} <b className="font-medium text-foreground">{missing.join(", ")}</b></p>
          ) : dirty ? (
            <p className="m-0 flex items-center gap-1.5 text-muted-foreground"><span className="size-1.5 rounded-full bg-warning-solid" />{t("저장하지 않은 변경 사항이 있습니다.")}</p>
          ) : (
            <p className="m-0 text-muted-foreground">{t("모든 필수 항목이 입력되었습니다.")}</p>
          )}
        </div>
        <Button type="button" variant="outline" onClick={requestClose}>{t("취소")}</Button>
        <Button type="button" disabled={creating || blocked} onClick={onSave}>
          {creating && <Loader2 className="animate-spin" />}
          {creating ? (editing ? t("저장 중...") : t("생성 중...")) : (editing ? t("저장") : t("시나리오 생성"))}
        </Button>
      </div>
    </Sheet>
  );
}
