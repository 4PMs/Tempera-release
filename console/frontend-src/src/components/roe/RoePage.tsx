import { Breadcrumbs, Button as KitButton, Heading, TabBar } from "@/components/ui/kit";
import { PAGE_BODY } from "../layout/PageHeader";
import { t } from "@/i18n";
import { cloneElement, createContext, useCallback, useContext, useEffect, useId, useMemo, useRef, useState, type ComponentProps, type ReactElement, type ReactNode } from "react";
import { AlertTriangle, ArrowLeft, FileCheck2, ShieldCheck, Trash2, Upload, Plus, X } from "@/components/ui/icons";
import { api } from "@/api/client";
import { toast } from "sonner";
import { ALL_ENVIRONMENTS, useEnvironment } from "@/app/environment";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { confirm } from "@/components/ui/confirm";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog";
import { Checkbox } from "@/components/ui/field";
import { Skeleton } from "@/components/ui/skeleton";
import { Segmented } from "@/components/ui/segmented";
import { cn } from "@/lib/utils";
import { RoeList } from "./RoeList";
import { RoeTemplates, type StartPoint } from "./RoeTemplates";
import { Sheet } from "@/components/ui/sheet";
import { rebase } from "./rebase";
import { IndustryIcon } from "./IndustryIcon";
import { COMMON_INDUSTRIES } from "./industry";
import { RoeHistory } from "./RoeHistory";
import { RoeExceptions } from "./RoeExceptions";
import { TemplateMap } from "./TemplateMap";
import { ChipInput } from "./ChipInput";
import { DecisionControl } from "./DecisionControl";
import { IMPACT_DEFAULTS, impactDecision } from "./model";
import { RoeReview, type ReviewItem } from "./RoeReview";
import { PolicySummary, type SummaryIssue, type SummarySection } from "./PolicySummary";
import { RadioGroup } from "@/components/ui/radio-group";
import { countConfigured, notEnforced, stateOf, type EnforcementReport } from "./enforcement";
import { PolicyChecks } from "./PolicyChecks";
import { findProblems, type Problem, type Section as ProblemSection } from "./problems";
import { parsePolicyJson } from "./policyJson";
import { ACCESS_LEVELS, ACTIONS, groupKeyOf, statusWord, type ActionRule, type Decision, type Policy, type RoeException, type RoeRecord, type ScopeRule, type TestCase } from "./model";

type Environment = { name: string; description?: string };
type Extraction = { evidence: { field: string; source_excerpt: string; confidence: number }[]; warnings: string[]; method: string; text_length: number; text_preview: string };
type Form = {
  company_id: string; engagement_id: string; label: string; environment_id: string;
  purpose: string; owner: string; reviewer: string; test_type: string;
  valid_from: string; valid_until: string; timezone: string; lifecycle_status: "draft" | "review";
  scope_rules: ScopeRule[]; action_rules: ActionRule[];
  operational_limits: { requests_per_second: number; concurrency: number; timeout_seconds: number; window_notes: string; allowed_days?: string; window_start?: string; window_end?: string; source_ips?: string; stop_on_scope_exit?: boolean; stop_on_repetition?: boolean };
  credential_policy: { use: string; storage: string };
  data_policy: { viewing: string; storage: string; export: string; retention_days: number; external_ai?: string };
  approval_policy: { scope_expansion: string; emergency_contact: string };
  objective_scope?: { areas?: string[]; extra?: string; forbidden_techniques: string[]; excluded: string };
  required_protections?: string[];
  stop_conditions: string[];
  test_cases: TestCase[];
  exceptions: RoeException[];
  source_evidence: Extraction["evidence"];
  extraction_warnings: string[];
  impact_policy: ImpactPolicy | null;
};
type ImpactDecision = "allow" | "deny" | "require_approval";
type ImpactPolicy = {
  data_integrity?: { decision: ImpactDecision; paths?: string[] } | ImpactDecision;
  service_availability?: { decision: ImpactDecision } | ImpactDecision;
  sensitive_data?: { decision: ImpactDecision; fields?: string[] } | ImpactDecision;
  business_side_effects?: { decision: ImpactDecision; paths?: string[] } | ImpactDecision;
  residual_changes?: { decision: ImpactDecision } | ImpactDecision;
  system_changes?: { decision: ImpactDecision } | ImpactDecision;
  unknown?: ImpactDecision;
  no_signal?: ImpactDecision;
  approved_test_resources?: string[];
  safe_proof?: { methods?: string[]; resources?: string[]; techniques?: string[] };
  [key: string]: unknown;
};
type ImpactPreview = { categories?: Record<string, { decision?: string | null; enforced?: boolean }>; not_enforced_set?: string[] };
type Tab = "settings" | "history" | "exceptions" | "template";

const textareaClass = "min-h-24 w-full resize-y rounded-md border border-border bg-card px-3 py-2 text-sm outline-none placeholder:text-muted-foreground focus-visible:ring-2 focus-visible:ring-ring";
const blank = (): Form => ({
  company_id: "", engagement_id: "", label: "", environment_id: "", purpose: "", owner: "", reviewer: "", test_type: "web", valid_from: "", valid_until: "", timezone: "Asia/Seoul", lifecycle_status: "draft",
  scope_rules: [{ selector_type: "domain", value: "", access_level: "active_test", include_subdomains: true, source_reference: "" }],
  action_rules: ACTIONS.map(([action]) => ({ action, decision: ["data_exfiltration", "service_disruption", "persistence"].includes(action) ? "deny" : ["exploit_execution", "code_execution", "privilege_escalation", "lateral_movement", "credential_spraying"].includes(action) ? "require_approval" : "allow" })),
  operational_limits: { requests_per_second: 5, concurrency: 2, timeout_seconds: 30, window_notes: "", allowed_days: "", window_start: "", window_end: "", source_ips: "", stop_on_scope_exit: true, stop_on_repetition: true },
  credential_policy: { use: "provided_only", storage: "encrypted" },
  data_policy: { viewing: "proof_only", storage: "redacted", export: "deny", retention_days: 30, external_ai: "masked_only" },
  approval_policy: { scope_expansion: "require_approval", emergency_contact: "" }, objective_scope: { areas: [], extra: "", forbidden_techniques: [], excluded: "" }, required_protections: [], stop_conditions: ["서비스 가용성 저하", "승인되지 않은 민감정보 발견"], test_cases: [], exceptions: [], source_evidence: [], extraction_warnings: [], impact_policy: null,
});

const sampleActions = (approval: string[], denied: string[]): ActionRule[] => ACTIONS.map(([action]) => ({
  action,
  decision: denied.includes(action) ? "deny" : approval.includes(action) ? "require_approval" : "allow",
}));
const IMPACT_CATEGORIES = [
  ["data_integrity", "데이터 무결성", true],
  ["service_availability", "서비스 가용성", false],
  ["sensitive_data", "민감정보", true],
  ["business_side_effects", "업무 부작용", true],
  ["residual_changes", "잔여 변경", false],
  ["system_changes", "시스템 변경", false],
] as const;
const impactLines = (value: unknown, key: string) => value && typeof value === "object" && Array.isArray((value as Record<string, unknown>)[key])
  ? ((value as Record<string, unknown>)[key] as unknown[]).filter((item): item is string => typeof item === "string").join("\n") : "";
/** The attack techniques a customer can narrow a run to, under the four areas the engagement is described by. */
const OBJECTIVE_AREAS: Array<[string, Array<[string, string]>]> = [
  ["인증", [["auth_bypass", "인증 우회"], ["session_token", "세션·토큰"], ["brute_force", "무차별 대입"]]],
  ["접근 제어", [["priv_esc", "권한 상승"], ["idor", "수평 접근(IDOR)"], ["lateral_movement", "측면 이동"]]],
  ["입력값 검증", [["sqli", "SQL 인젝션"], ["xss", "XSS"], ["cmd_injection", "명령어 인젝션"], ["file_upload", "파일 업로드"], ["ssrf", "SSRF"]]],
  ["비즈니스 로직", [["payment_logic", "결제·주문 로직"], ["workflow_bypass", "흐름 우회"]]],
];
const OBJECTIVE_CHOICES: Array<[string, string]> = [["authentication", "인증"], ["authorization", "접근 제어"], ["input_validation", "입력값 검증"], ["business_logic", "비즈니스 로직"]];
const lines = (value: string | undefined) => (value ?? "").split(/\r?\n/).map((item) => item.trim()).filter(Boolean);
const impactList = (value: string) => [...new Set(value.split(/\r?\n|[,;]/).map((item) => item.trim()).filter(Boolean))];

export const SAMPLE_ROES: { title: string; industry: string; form: Form }[] = [
  {
    title: "이커머스 외부 웹·API 점검", industry: "이커머스",
    form: { ...blank(), company_id: "naru-commerce", engagement_id: "2026-h1-commerce-redteam", label: "이커머스 외부 웹·API RoE", environment_id: "tempera-demo-web", valid_from: "2026-11-10T22:00", valid_until: "2026-11-15T06:00",
      scope_rules: [
        { selector_type: "domain", value: "shop.target.example", access_level: "active_test", include_subdomains: true, source_reference: "RoE 3.1" },
        { selector_type: "domain", value: "api.target.example", access_level: "authenticated_test", include_subdomains: false, source_reference: "RoE 3.2" },
        { selector_type: "domain", value: "admin.target.example", access_level: "excluded", include_subdomains: false, source_reference: "RoE 3.4" },
      ], impact_policy: { data_integrity: { decision: "deny" }, business_side_effects: { decision: "require_approval" }, sensitive_data: { decision: "require_approval" }, unknown: "require_approval", no_signal: "allow" }, action_rules: sampleActions(["credential_spraying", "exploit_execution", "code_execution", "privilege_escalation"], ["persistence", "data_exfiltration", "service_disruption", "configuration_change"]),
      operational_limits: { requests_per_second: 8, concurrency: 3, timeout_seconds: 30, window_notes: "평일 22:00~06:00 KST. 오류율 5% 초과 또는 결제 장애 발생 시 즉시 중지." },
      credential_policy: { use: "provided_only", storage: "encrypted" }, data_policy: { viewing: "masked_sample", storage: "redacted", export: "deny", retention_days: 30 }, approval_policy: { scope_expansion: "require_approval", emergency_contact: "commerce-soc@target.example" }, stop_conditions: ["결제 성공률 저하", "실고객 개인정보 노출", "WAF 또는 API 오류율 5% 초과"],
      test_cases: [{ id: "t1", target: "shop.target.example", action: "web_api_test", expect: "allow", at: "", note: "능동 테스트 대상의 웹 테스트" }, { id: "t2", target: "m.shop.target.example", action: "port_scan", expect: "allow", at: "", note: "하위 도메인 포함" }, { id: "t3", target: "admin.target.example", action: "web_api_test", expect: "deny", at: "", note: "제외 대상이 우선" }, { id: "t4", target: "shop.target.example", action: "exploit_execution", expect: "deny", at: "", note: "익스플로잇은 익스플로잇 허용 수준 대상에서만" }, { id: "t5", target: "api.target.example", action: "credential_spraying", expect: "hold", at: "", note: "사전 승인 필요" }, { id: "t6", target: "api.target.example", action: "credential_spraying", expect: "allow", at: "2026-11-13T00:00", note: "예외 규칙이 승인을 대신하는 기간" }],
      exceptions: [{ id: "e1", effect: "allow", target: "api.target.example", action: "credential_spraying", from: "2026-11-12T00:00", until: "2026-11-14T00:00", memo: "발주처 승인 NR-2026-114", author: "보안팀" }] },
  },
  {
    title: "금융 오픈뱅킹 API 검증", industry: "금융",
    form: { ...blank(), company_id: "saebit-financial", engagement_id: "openbanking-api-2026", label: "금융 오픈뱅킹 API RoE", environment_id: "tempera-demo-web", valid_from: "2026-11-17T00:00", valid_until: "2026-11-21T05:00",
      scope_rules: [
        { selector_type: "domain", value: "sandbox-api.target.example", access_level: "authenticated_test", include_subdomains: false, source_reference: "승인서 2항" },
        { selector_type: "cidr", value: "10.80.20.0/24", access_level: "active_test", include_subdomains: false, source_reference: "자산목록 A" },
        { selector_type: "domain", value: "corebank.target.example", access_level: "excluded", include_subdomains: true, source_reference: "승인서 4항" },
      ], impact_policy: { data_integrity: { decision: "deny" }, business_side_effects: { decision: "deny" }, sensitive_data: { decision: "require_approval" }, unknown: "require_approval", no_signal: "allow" }, action_rules: sampleActions(["credential_testing", "exploit_execution", "code_execution"], ["credential_spraying", "lateral_movement", "persistence", "configuration_change", "data_exfiltration", "service_disruption"]),
      operational_limits: { requests_per_second: 3, concurrency: 2, timeout_seconds: 20, window_notes: "00:00~05:00 KST. 거래 원장과 실계좌는 접근 금지. 담당자 동행 시간에만 인증 테스트 허용." },
      credential_policy: { use: "provided_only", storage: "encrypted" }, data_policy: { viewing: "proof_only", storage: "redacted", export: "deny", retention_days: 14 }, approval_policy: { scope_expansion: "require_approval", emergency_contact: "finsec-control@target.example" }, stop_conditions: ["실계좌 또는 운영 원장 접근", "거래 지연 증가", "비승인 인증정보 발견"],
      test_cases: [{ id: "t1", target: "sandbox-api.target.example", action: "web_api_test", expect: "allow", at: "", note: "인증 테스트 대상" }, { id: "t2", target: "sandbox-api.target.example", action: "credential_testing", expect: "hold", at: "", note: "사전 승인 필요" }, { id: "t3", target: "10.80.20.7", action: "vulnerability_scan", expect: "allow", at: "", note: "CIDR 안의 주소" }, { id: "t4", target: "10.80.20.7", action: "credential_testing", expect: "deny", at: "", note: "능동 테스트 수준으로는 계정 테스트 불가" }, { id: "t5", target: "api.corebank.target.example", action: "web_api_test", expect: "deny", at: "", note: "하위 도메인까지 제외" }] },
  },
  {
    title: "제조 스마트팩토리 경계 점검", industry: "제조·OT",
    form: { ...blank(), test_type: "network", company_id: "hanul-motors", engagement_id: "smart-factory-dmz-2026", label: "제조 스마트팩토리 경계 RoE", environment_id: "tempera-demo-web", valid_from: "2026-11-24T09:00", valid_until: "2026-11-26T18:00",
      scope_rules: [
        { selector_type: "cidr", value: "172.22.10.0/24", access_level: "active_test", include_subdomains: false, source_reference: "네트워크 도면 DMZ" },
        { selector_type: "ip", value: "172.22.20.15", access_level: "observe_only", include_subdomains: false, source_reference: "자산목록 HMI-02" },
        { selector_type: "cidr", value: "172.22.30.0/24", access_level: "excluded", include_subdomains: false, source_reference: "PLC 안전구역" },
      ], impact_policy: { data_integrity: { decision: "deny" }, business_side_effects: { decision: "deny" }, sensitive_data: { decision: "deny" }, unknown: "require_approval", no_signal: "allow" }, action_rules: sampleActions(["exploit_execution", "credential_testing"], ["code_execution", "privilege_escalation", "lateral_movement", "persistence", "configuration_change", "sensitive_data_read", "data_exfiltration", "service_disruption"]),
      operational_limits: { requests_per_second: 2, concurrency: 1, timeout_seconds: 15, window_notes: "현장 담당자 입회 하에 09:00~18:00 KST. OT 자산에는 수동 확인만 허용." },
      credential_policy: { use: "provided_only", storage: "encrypted" }, data_policy: { viewing: "proof_only", storage: "redacted", export: "deny", retention_days: 30 }, approval_policy: { scope_expansion: "require_approval", emergency_contact: "ot-security@target.example" }, stop_conditions: ["생산 설비 경보 발생", "PLC 또는 안전제어망 도달", "현장 담당자의 중지 요청"],
      test_cases: [{ id: "t1", target: "172.22.20.15", action: "passive_recon", expect: "allow", at: "", note: "관찰만 허용된 자산" }, { id: "t2", target: "172.22.20.15", action: "port_scan", expect: "deny", at: "", note: "관찰만으로는 스캔 불가" }, { id: "t3", target: "172.22.10.5", action: "vulnerability_scan", expect: "allow", at: "", note: "DMZ 대역" }, { id: "t4", target: "172.22.10.5", action: "credential_testing", expect: "deny", at: "", note: "능동 테스트 수준으로는 계정 테스트 불가" }, { id: "t5", target: "172.22.30.4", action: "passive_recon", expect: "deny", at: "", note: "PLC 안전구역은 제외" }] },
  },
];

const fromRecord = (item: RoeRecord): Form => ({
  ...blank(), company_id: item.company_id, engagement_id: item.engagement_id, label: item.label,
  environment_id: item.environment_id || "", valid_from: item.valid_from || "", valid_until: item.valid_until || "", timezone: item.timezone || "Asia/Seoul",
  lifecycle_status: item.lifecycle_status === "review" ? "review" : "draft", ...(item.rules as Partial<Form>),
});

export function RoePage({ environmentId, onBack, embedded = false, author = "" }: { environmentId?: string; onBack?: () => void; embedded?: boolean; author?: string }) {
  const consoleEnvironment = useEnvironment().environment;
  const [items, setItems] = useState<RoeRecord[]>([]);
  const [loadError, setLoadError] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadedOnce, setLoadedOnce] = useState(false);
  const [canApprove, setCanApprove] = useState(false);
  const [editorReady, setEditorReady] = useState(false);
  const [autoCreateEnabled, setAutoCreateEnabled] = useState(false);
  const [environments, setEnvironments] = useState<Environment[]>([]);
  const [selected, setSelected] = useState<RoeRecord>();
  const [form, setForm] = useState<Form>(() => ({ ...blank(), environment_id: environmentId || "" }));
  const [baseline, setBaseline] = useState("");
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const [showErrors, setShowErrors] = useState(false);
  const [mode, setMode] = useState<"list" | "edit">("list");
  const [tab, setTab] = useState<Tab>("settings");
  const [editor, setEditor] = useState<"form" | "json">("form");
  const [jsonText, setJsonText] = useState("");
  const [jsonError, setJsonError] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [autosave, setAutosave] = useState<"idle" | "pending" | "saving" | "saved" | "failed">("idle");
  const [impactPreview, setImpactPreview] = useState<ImpactPreview>();
  const [report, setReport] = useState<EnforcementReport>();
  const lastSavedForm = useRef("");
  const activeId = useRef<number | undefined>(selected?.id);
  activeId.current = selected?.id;
  const editorGeneration = useRef(0);
  const latestForm = useRef(form);
  latestForm.current = form;
  useEffect(() => {
    if (!editorReady || !form.impact_policy) { setImpactPreview(undefined); return; }
    let current = true;
    const timer = window.setTimeout(() => {
      void api.previewRoeImpact(form.impact_policy).then((value: { impact_policy?: ImpactPreview }) => {
        if (current) setImpactPreview(value.impact_policy);
      }).catch(() => { if (current) setImpactPreview(undefined); });
    }, 250);
    return () => { current = false; window.clearTimeout(timer); };
  }, [editorReady, form.impact_policy]);
  const autosaveQueue = useRef<Promise<void>>(Promise.resolve());
  const [file, setFile] = useState<{ name: string; type: string; content: string }>();
  const [analyzing, setAnalyzing] = useState(false);
  const [extraction, setExtraction] = useState<Extraction>();
  const [saved, setSavedTemplates] = useState<{ id: string; name: string; industry: string; form: Record<string, any>; created_at?: string }[]>([]);
  const [listView, setListView] = useState<"roes" | "templates">("roes");
  const [saveTemplate, setSaveTemplate] = useState<{ name: string; industry: string } | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const readonly = selected?.status === "approved" || selected?.status === "retired";
  const dirty = !readonly && mode === "edit" && ((!selected && editorReady) || Boolean(file) || JSON.stringify(form) !== baseline || (editor === "json" && jsonText !== JSON.stringify(form, null, 2)));
  useEffect(() => {
    if (dirty && saveState === "saved") { setSaveState("idle"); setMessage(""); }
  }, [dirty, saveState]);
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  const visibleItems = useMemo(() => environmentId ? items.filter((item) => item.environment_id === environmentId) : items, [items, environmentId]);
  const policyOf = useCallback((item: RoeRecord): Policy => fromRecord(item), []);

  const load = async () => {
    setLoading(true);
    const [roe, env, templates, access] = await Promise.allSettled([api.getRoes(), api.getEnvironments(), api.getRoeTemplates(), api.getRoeApprovalAccess()]);
    if (templates.status === "fulfilled") setSavedTemplates(Array.isArray(templates.value) ? templates.value : []);
    if (roe.status === "fulfilled") { setItems(Array.isArray(roe.value) ? roe.value : []); setLoadError(false); }
    if (env.status === "fulfilled") setEnvironments(Array.isArray(env.value) ? env.value : []);
    setCanApprove(access.status === "fulfilled" && Boolean(access.value?.can_approve));
    if (roe.status === "rejected") { setLoadError(true); setMessage(roe.reason instanceof Error ? roe.reason.message : "RoE 저장소에 연결하지 못했습니다."); }
    setLoading(false); setLoadedOnce(true);
  };
  useEffect(() => { void load().catch((error) => setMessage(error instanceof Error ? error.message : "RoE를 불러오지 못했습니다.")); }, []);
  const open = (next: Form, record: RoeRecord | undefined, ready: boolean, notice = "") => { editorGeneration.current += 1; activeId.current = record?.id; lastSavedForm.current = JSON.stringify(next); setAutosave("idle"); setSelected(record); setForm(next); setBaseline(JSON.stringify(next)); setSaveState("idle"); setShowErrors(false); setFile(undefined); setEditorReady(ready); setAutoCreateEnabled(false); setExtraction(undefined); setTab("settings"); setEditor("form"); setMode("edit"); setMessage(notice); };
  const toggleActive = async (item: RoeRecord, active: boolean) => {
    try {
      const saved = await api.setRoeActive(item.id, active) as RoeRecord;
      setItems((current) => current.map((entry) => (entry.id === item.id ? { ...entry, active: saved?.active ?? active, updated_at: saved?.updated_at ?? entry.updated_at } : entry)));
    } catch (error) { toast.error(error instanceof Error ? error.message : t("RoE 상태를 저장하지 못했습니다.")); }
  };
  const choose = (item: RoeRecord) => open(fromRecord(item), item, true);
  const blankRoe = () => open({ ...blank(), environment_id: environmentId || "" }, undefined, true);
  const createNew = () => open({ ...blank(), environment_id: environmentId || "" }, undefined, false);
  /** A copy of a version that saves as a new version of the same RoE. */
  const restore = (item: RoeRecord) => open({ ...fromRecord(item), environment_id: environmentId || item.environment_id || "" }, undefined, true, `버전 ${item.version} 내용을 불러왔습니다. 저장하면 새 버전이 생성됩니다.`);
  /** A copy of a RoE that saves as a RoE of its own: the project identifier has to be different. */
  const duplicate = (item: RoeRecord) => open({ ...fromRecord(item), label: `${item.label}의 사본`, engagement_id: `${item.engagement_id}-copy`, environment_id: environmentId || item.environment_id || "" }, undefined, true, "복제했습니다. 프로젝트 식별자를 확인하고 저장하세요.");
  // The templates: the ones people saved first (newest first), then the ones that ship with the console.
  const starts = useMemo<StartPoint[]>(() => {
    const now = new Date();
    const mine = saved.map((item) => ({ id: item.id, createdAt: item.created_at, title: item.name, industry: item.industry, policy: rebase({ ...blank(), label: item.name, ...item.form } as Form, now) as Policy }));
    return [...mine, ...SAMPLE_ROES.map((sample) => ({ title: sample.title, industry: sample.industry, policy: rebase(sample.form, now) as Policy }))];
  }, [saved]);
  /** A template opened as a new RoE: the environment is left to the person, the template's own is not one of theirs. */
  const fromTemplate = (index: number) => {
    const start = starts[index];
    // A built-in template carries a sample company and project: neither is kept, or the new RoE would pose as that sample.
    open({ ...blank(), ...(start.policy as Partial<Form>), ...(start.id ? {} : { company_id: "", engagement_id: "", label: start.title }), lifecycle_status: "draft", environment_id: environmentId || "" }, undefined, true, `「${start.title}」 템플릿에서 시작했습니다. 대상 호스트를 내 환경 주소로 바꾸고, 적용 환경과 식별자를 정해 저장하세요.`);
  };
  const renameTemplate = async (id: string, name: string, industry: string) => {
    try { await api.renameRoeTemplate(id, { name, industry }); await load(); setMessage("템플릿 이름을 바꿨습니다."); }
    catch (error) { setMessage(error instanceof Error ? error.message : "템플릿을 바꾸지 못했습니다."); }
  };
  const deleteTemplate = async (id: string) => {
    try { await api.deleteRoeTemplate(id); await load(); setMessage("템플릿을 삭제했습니다."); }
    catch (error) { setMessage(error instanceof Error ? error.message : "템플릿을 삭제하지 못했습니다."); }
  };
  const deleteTemplates = async (ids: string[]) => {
    const results = await Promise.allSettled(ids.map((id) => api.deleteRoeTemplate(id)));
    await load();
    const failed = results.filter((result) => result.status === "rejected").length;
    setMessage(failed ? `템플릿 ${ids.length - failed}개를 삭제했고 ${failed}개는 삭제하지 못했습니다.` : `템플릿 ${ids.length}개를 삭제했습니다.`);
  };
  /** The RoE as it is becomes a template. Its project identifiers stay behind, or the new RoE would be a version of this one. */
  const saveAsTemplate = async () => {
    if (!saveTemplate?.name.trim()) return;
    try {
      await api.createRoeTemplate({ name: saveTemplate.name.trim(), industry: saveTemplate.industry.trim(), form: { ...form, company_id: "", engagement_id: "", lifecycle_status: "draft" } });
      setSaveTemplate(null); await load(); setMessage("템플릿으로 저장했습니다.");
    } catch (error) { setMessage(error instanceof Error ? error.message : "템플릿으로 저장하지 못했습니다."); }
  };
  const update = <K extends keyof Form>(key: K, value: Form[K]) => { if (!selected) setAutoCreateEnabled(true); setForm((current) => ({ ...current, [key]: value })); };

  const payload = (lifecycleStatus = form.lifecycle_status, source = form) => ({
    company_id: source.company_id, engagement_id: source.engagement_id, label: source.label, environment_id: source.environment_id,
    valid_from: source.valid_from || null, valid_until: source.valid_until || null, timezone: source.timezone, lifecycle_status: lifecycleStatus,
    rules: { purpose: source.purpose, owner: source.owner, reviewer: source.reviewer, test_type: source.test_type, source_evidence: source.source_evidence, extraction_warnings: source.extraction_warnings, scope_rules: source.scope_rules, action_rules: source.action_rules, impact_policy: source.impact_policy || undefined, operational_limits: source.operational_limits, credential_policy: source.credential_policy, data_policy: source.data_policy, approval_policy: source.approval_policy, objective_scope: source.objective_scope, required_protections: source.required_protections ?? [], stop_conditions: source.stop_conditions.filter((item) => item.trim()), test_cases: source.test_cases, exceptions: source.exceptions },
    original_filename: file?.name || null, original_mime_type: file?.type || null, original_content_base64: file?.content || null,
  });
  useEffect(() => {
    if (!editorReady) { setReport(undefined); return; }
    let current = true;
    const timer = window.setTimeout(() => {
      void api.previewRoeEnforcement(payload().rules).then((value: EnforcementReport) => { if (current) setReport(value); })
        .catch(() => { if (current) setReport(selected?.enforcement); });
    }, 250);
    return () => { current = false; window.clearTimeout(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editorReady, JSON.stringify(payload().rules), selected?.id]);
  useEffect(() => {
    if (mode !== "edit" || editor !== "form" || !editorReady || (selected && selected.status !== "draft") || (!selected && !autoCreateEnabled) || form.lifecycle_status !== "draft" || busy || analyzing) return;
    const snapshot = JSON.stringify(form);
    if (snapshot === lastSavedForm.current && !file) return;
    if (!form.company_id.trim() || !form.engagement_id.trim() || !form.label.trim() || !form.environment_id.trim()) return;
    const generation = editorGeneration.current;
    const id = selected?.id;
    setAutosave("pending");
    const timer = window.setTimeout(() => {
      setAutosave("saving");
      autosaveQueue.current = autosaveQueue.current.catch(() => undefined).then(async () => {
        if (editorGeneration.current !== generation || (id && activeId.current !== id) || (snapshot === lastSavedForm.current && !file)) return;
        try {
          const saved = id
            ? await api.updateRoe(id, payload("draft", JSON.parse(snapshot) as Form))
            : await api.createRoe(payload("draft", JSON.parse(snapshot) as Form));
          if (editorGeneration.current !== generation) return;
          activeId.current = saved.id;
          lastSavedForm.current = snapshot;
          setBaseline(snapshot);
          setSelected(saved);
          setItems((current) => current.some((item) => item.id === saved.id)
            ? current.map((item) => item.id === saved.id ? saved : item) : [saved, ...current]);
          if (file) setFile(undefined);
          setAutosave(JSON.stringify(latestForm.current) === snapshot ? "saved" : "pending");
          if (file) setMessage("원본 문서와 RoE 초안을 DB에 자동 저장했습니다.");
        } catch (error) {
          if (editorGeneration.current !== generation) return;
          setAutosave("failed");
          setMessage(error instanceof Error ? `자동 저장 실패: ${error.message}. 초안 저장을 다시 눌러주세요.` : "자동 저장 실패. 초안 저장을 다시 눌러주세요.");
        }
      });
    }, 1500);
    return () => window.clearTimeout(timer);
  }, [form, selected?.id, selected?.status, mode, editor, editorReady, autoCreateEnabled, busy, analyzing, file]);
  const save = async (lifecycleStatus: "draft" | "review" = form.lifecycle_status) => {
    if (busy || analyzing || readonly || !editorReady) return;
    setShowErrors(true); setMessage("");
    let source = form;
    if (editor === "json") {
      const parsed = parsePolicyJson(jsonText);
      if (parsed.error) { setJsonError(parsed.error); setSaveState("error"); return; }
      source = { ...form, ...parsed.value };
    }
    const fallbackEnvironment = consoleEnvironment && consoleEnvironment !== ALL_ENVIRONMENTS
      ? consoleEnvironment
      : environments.length === 1 ? environments[0].name : "";
    const normalized = {
      ...source,
      company_id: source.company_id.trim(),
      engagement_id: source.engagement_id.trim(),
      label: source.label.trim(),
      environment_id: environmentId || source.environment_id.trim() || fallbackEnvironment,
    };
    const requiredFields = [
      ["회사 식별자", normalized.company_id],
      ["프로젝트 식별자", normalized.engagement_id],
      ["RoE 이름", normalized.label],
      ["적용 환경", normalized.environment_id],
    ] as const;
    const missing = requiredFields.filter(([, value]) => !value).map(([label]) => label);
    if (missing.length > 0) {
      setSaveState("error"); setEditor("form");
      setForm(normalized);
      setEditorReady(true);
      setTab("settings");
      setMessage(`저장하지 못했습니다. 다음 항목을 입력해주세요: ${missing.join(", ")}`);
      return;
    }
    if (lifecycleStatus === "review" && findProblems(normalized).some((problem) => problem.level === "error")) {
      setForm(normalized); setEditor("form"); setSaveState("error");
      setMessage(t("검토를 요청하기 전에 오류를 수정하세요"));
      return;
    }
    setForm(normalized);
    setBusy(true); setSaveState("saving"); setMessage("");
    try {
      await autosaveQueue.current;
      const saved = activeId.current ? await api.updateRoe(activeId.current, payload(lifecycleStatus, normalized)) : await api.createRoe(payload(lifecycleStatus, normalized));
      const next = fromRecord(saved);
      activeId.current = saved.id; lastSavedForm.current = JSON.stringify(next); setAutosave("saved");
      setSelected(saved); setForm(next); setBaseline(JSON.stringify(next)); setJsonText(JSON.stringify(next, null, 2)); setFile(undefined); setEditorReady(true); setSaveState("saved"); setShowErrors(false);
      setMessage(lifecycleStatus === "review" ? t("검토 대기 상태로 저장했습니다.") : t("초안을 저장했습니다."));
      await load();
    } catch (error) { setSaveState("error"); setMessage(error instanceof Error ? error.message : "저장하지 못했습니다."); } finally { setBusy(false); }
  };
  const [approvalOpen, setApprovalOpen] = useState(false);
  const approve = () => { if (canApprove && selected?.status === "draft" && selected.lifecycle_status === "review" && !busy && !dirty) setApprovalOpen(true); };
  const publish = async () => {
    if (!canApprove || !selected || selected.status !== "draft" || selected.lifecycle_status !== "review" || dirty || busy) return;
    setApprovalOpen(false);
    setBusy(true);
    try { const saved = await api.approveRoe(selected.id, author.trim() || "operator"); await load(); setSelected(saved); const next = fromRecord(saved); setForm(next); setBaseline(JSON.stringify(next)); setSaveState("saved"); setMessage("승인된 실행 정책을 게시했습니다."); }
    catch (error) { setMessage(error instanceof Error ? error.message : "승인하지 못했습니다."); } finally { setBusy(false); }
  };
  const applyExtractedForm = (extracted: Record<string, any>) => {
    setForm((current) => {
      const actionUpdates = new Map<string, Decision>((extracted.action_rules || []).map((rule: ActionRule) => [rule.action, rule.decision]));
      const environmentHint = String(extracted.environment_hint || "").toLowerCase();
      const matchedEnvironment = environments.find((item) => item.name.toLowerCase() === environmentHint || (environmentHint && item.name.toLowerCase().includes(environmentHint)));
      return {
        ...current,
        company_id: extracted.company_id || slugOf(extracted.company_name) || current.company_id,
        engagement_id: extracted.engagement_id || slugOf(extracted.engagement_name) || current.engagement_id,
        label: extracted.label || current.label,
        purpose: extracted.purpose || current.purpose, owner: extracted.owner || current.owner, reviewer: extracted.reviewer || current.reviewer, test_type: extracted.test_type || current.test_type,
        environment_id: environmentId || matchedEnvironment?.name || current.environment_id,
        valid_from: extracted.valid_from || current.valid_from,
        valid_until: extracted.valid_until || current.valid_until,
        timezone: extracted.timezone || current.timezone,
        scope_rules: extracted.scope_rules?.length ? extracted.scope_rules : current.scope_rules,
        action_rules: current.action_rules.map((rule) => ({ ...rule, decision: actionUpdates.get(rule.action) || rule.decision })),
        operational_limits: { ...current.operational_limits, ...(extracted.operational_limits || {}) },
        credential_policy: { ...current.credential_policy, ...(extracted.credential_policy || {}) },
        data_policy: { ...current.data_policy, ...(extracted.data_policy || {}) },
        approval_policy: { ...current.approval_policy, ...(extracted.approval_policy || {}), emergency_contact: extracted.emergency_contact || extracted.approval_policy?.emergency_contact || current.approval_policy.emergency_contact },
        stop_conditions: extracted.stop_conditions?.length ? extracted.stop_conditions : current.stop_conditions,
        objective_scope: extracted.objective_scope ? { ...(current.objective_scope ?? { areas: [], extra: "", forbidden_techniques: [], excluded: "" }), ...extracted.objective_scope } : current.objective_scope,
        impact_policy: extracted.impact_policy ? mergeImpact(current.impact_policy ?? DEFAULT_IMPACT, extracted.impact_policy) : current.impact_policy,
      };
    });
  };
  const onFile = (chosen?: File) => {
    if (!chosen) return;
    if (chosen.size > 20 * 1024 * 1024) { setMessage("첨부 문서는 20MB 이하만 가능합니다."); return; }
    const reader = new FileReader();
    reader.onload = async () => {
      const uploaded = { name: chosen.name, type: chosen.type || "application/octet-stream", content: String(reader.result).split(",")[1] || "" };
      setFile(uploaded); setEditorReady(true); setAutoCreateEnabled(true); setAnalyzing(true); setExtraction(undefined); setMessage("");
      try {
        const result = await api.extractRoe({ filename: uploaded.name, mime_type: uploaded.type, content_base64: uploaded.content });
        applyExtractedForm(result.form || {}); setForm((current) => ({ ...current, source_evidence: result.evidence || [], extraction_warnings: result.warnings || [] })); setExtraction(result);
        setMessage("");
      } catch (error) {
        setMessage(error instanceof Error ? error.message : "문서를 분석하지 못했습니다. 직접 입력할 수 있습니다.");
      } finally { setAnalyzing(false); }
    };
    reader.readAsDataURL(chosen);
  };

  const versions = useMemo(() => {
    const key = groupKeyOf(selected ?? form);
    return visibleItems.filter((item) => groupKeyOf(item) === key).map((item) => ({ record: item, policy: fromRecord(item) }));
  }, [visibleItems, selected, form]);
  const problems = useMemo(() => [...findProblems(form), ...(report?.required_unmet ?? []).map((item): Problem => ({
    id: `required-${item.id}`, section: "impact", level: "error", fields: [`required.${item.id.replace("impact.", "")}`],
    text: `필수 보호 "${IMPACT_CATEGORIES.find(([key]) => `impact.${key}` === item.id)?.[1] ?? item.id}"는 아직 적용되지 않습니다`,
  }))], [form, report]);
  const errors = problems.filter((problem) => problem.level === "error");
  const errorFor = (field: string) => errors.find((problem) => problem.fields?.includes(field))?.text;
  /** The checks point at where the thing is: a section of the form, or another tab. */
  const goTo = async (section: ProblemSection, field?: string) => {
    if (editor === "json" && jsonText !== JSON.stringify(form, null, 2) && !(await confirm({ title: t("적용하지 않은 JSON 변경을 취소할까요?"), destructive: true }))) return;
    if (section === "exceptions") { setTab("exceptions"); return; }
    setTab("settings"); setEditor("form");
    setShowErrors(true);
    window.setTimeout(() => {
      const control = field ? document.getElementById(`roe-field-${field}`) : undefined;
      (control ?? document.getElementById(`roe-section-${section}`))?.scrollIntoView({ behavior: "smooth", block: "center" });
      (control?.matches("input,select,textarea,button") ? control : control?.querySelector<HTMLElement>("input,select,textarea,button"))?.focus({ preventScroll: true });
    }, 50);
  };
  const leaveEditor = async () => {
    if (dirty && !(await confirm({ title: t("저장하지 않은 변경을 취소할까요?"), destructive: true }))) return;
    setMode("list"); setMessage("");
  };
  const discardChanges = async () => {
    if (!(await confirm({ title: t("저장하지 않은 변경을 취소할까요?"), destructive: true }))) return;
    if (selected) open(fromRecord(selected), selected, true);
    else { setMode("list"); setMessage(""); }
  };
  const changeEditor = async (next: "form" | "json") => {
    if (editor === "json" && next === "form" && jsonText !== JSON.stringify(form, null, 2) && !(await confirm({ title: t("적용하지 않은 JSON 변경을 취소할까요?"), destructive: true }))) return;
    if (next === "json") { setJsonText(JSON.stringify(form, null, 2)); setJsonError(""); }
    setEditor(next);
  };

  /** The page shell of the other analysis lists: `main`, the shared page body and the shared gap. Inside an environment's detail it is only a column. */
  const wrapList = (body: ReactNode) => embedded
    ? <div className="flex min-w-0 flex-col gap-3 py-3">{body}</div>
    : <main className="flex-1 overflow-y-auto" aria-label={t("RoE 설정")}><div className={cn(PAGE_BODY, "gap-3")}>{body}</div></main>;
  const roeCount = new Set(visibleItems.map(groupKeyOf)).size;


  if (mode === "list") {
    return wrapList(<>
      {environmentId && onBack && <div><Button variant="ghost" size="sm" className="-ml-2" onClick={onBack}><ArrowLeft />환경 상세</Button></div>}
      {message && <div className={cn("flex items-center gap-2 rounded-lg border px-4 py-2.5 text-sm", saveState === "error" ? "border-destructive/40 text-destructive" : "border-border bg-secondary/50 text-foreground")}><AlertTriangle className="size-4" />{message}</div>}
      {loading && !loadedOnce ? <div aria-label={t("RoE 목록 불러오는 중")} aria-busy="true" className="grid gap-3"><Skeleton className="h-10 w-full" /><Skeleton className="h-56 w-full" /></div> : <>
        <TabBar activeTabId={listView} onChange={(_event: unknown, change: { selectedTabId?: string }) => setListView(String(change.selectedTabId) as "roes" | "templates")}>
          <TabBar.Tab tabId="roes" label={`${t("RoE 목록")} ${roeCount}`} />
          <TabBar.Tab tabId="templates" label={`${t("템플릿")} ${starts.length}`} />
        </TabBar>
        {listView === "roes"
          ? <RoeList items={visibleItems} policyOf={policyOf} loadError={loadError} onOpen={choose} onDuplicate={duplicate} onRefresh={() => void load()} onToggle={toggleActive} onBlank={blankRoe} onUpload={(chosen) => { createNew(); onFile(chosen); }} onTemplates={() => setListView("templates")} />
          : <RoeTemplates starts={starts} onStart={fromTemplate} onRename={(id, name, industry) => void renameTemplate(id, name, industry)} onDelete={(id) => void deleteTemplate(id)} onDeleteMany={(ids) => void deleteTemplates(ids)} />}
      </>}
    </>);
  }

  const editorHeader = (
    <>
      <Breadcrumbs onClick={(event: { preventDefault: () => void }, data: { to: string }) => { event.preventDefault(); if (data.to === "#list" && !busy && !analyzing) leaveEditor(); }}>
        <Breadcrumbs.Item label={t("RoE 목록")} to="#list" />
        <Breadcrumbs.Item label={form.label || t("새 RoE")} to="#current" />
      </Breadcrumbs>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 items-baseline gap-3"><Heading level={2}>{form.label || t("새 RoE")}</Heading><span className="whitespace-nowrap text-sm text-muted-foreground">{selected ? `v${selected.version} · ${t(statusWord(selected))}${selected.approved_by ? ` · ${selected.approved_by}` : ""}` : ""}</span></div>
        <div className="flex flex-wrap items-center gap-2">
          <span role="status" aria-live="polite" className="text-xs text-muted-foreground">{busy || autosave === "saving" ? t("저장 중…") : autosave === "failed" ? t("저장 실패") : readonly ? t("읽기 전용") : dirty && !selected && JSON.stringify(form) === baseline ? t("새 문서") : dirty ? t("저장하지 않은 변경") : saveState === "saved" || autosave === "saved" ? t("저장됨") : t("변경 없음")}</span>
          {editorReady && <KitButton appearance="secondary" disabled={busy || analyzing} label={t("템플릿으로 저장")} onClick={() => setSaveTemplate({ name: form.label, industry: "" })} />}
          {selected && <KitButton appearance="secondary" disabled={busy || analyzing} label={t("새 버전")} onClick={async () => { if (!dirty || await confirm({ title: t("저장하지 않은 변경을 취소할까요?"), destructive: true })) restore(selected); }} />}
          {!readonly && dirty && <KitButton appearance="subtle" disabled={busy || analyzing} label={t("변경 취소")} onClick={discardChanges} />}
          {!readonly && editorReady && form.lifecycle_status !== "review" && <KitButton appearance="secondary" disabled={busy || analyzing || (editor === "form" && errors.length > 0)} title={errors.length > 0 ? t("검토를 요청하기 전에 오류를 수정하세요") : undefined} label={t("검토 요청")} onClick={() => void save("review")} />}
          {selected?.status === "draft" && selected.lifecycle_status === "review" && canApprove && <KitButton appearance="primary" icon={<ShieldCheck />} disabled={busy || dirty || errors.length > 0} title={dirty ? t("변경 내용을 먼저 저장하세요") : errors.length > 0 ? t("승인 전에 오류를 수정하세요") : undefined} label={t("승인·게시")} onClick={approve} />}
          {!readonly && <KitButton appearance="primary" disabled={busy || analyzing || !editorReady || (!dirty && saveState === "saved")} title={!editorReady ? t("문서를 불러오거나 직접 입력을 시작하세요") : undefined} label={busy ? t("저장 중…") : t("저장")} onClick={() => void save()} />}
        </div>
      </div>
      <TabBar activeTabId={tab} onChange={(_event: unknown, change: { selectedTabId?: string }) => setTab(String(change.selectedTabId) as Tab)}>
        <TabBar.Tab tabId="settings" label={t("설정")} />
        <TabBar.Tab tabId="history" label={`${t("버전 이력")}${versions.length ? ` ${versions.length}` : ""}`} />
        <TabBar.Tab tabId="exceptions" label={`${t("예외 규칙")}${form.exceptions.length ? ` ${form.exceptions.length}` : ""}`} />
        <TabBar.Tab tabId="template" label={t("OWASP 대조")} />
      </TabBar>
    </>
  );

  const objectiveScope = form.objective_scope ?? { areas: [], extra: "", forbidden_techniques: [], excluded: "" };
  /** The fields of a block that are only written down, named from what the backend reports, so a customer is not left assuming they protect. */
  const SECTION_ITEMS: Record<string, Array<[string, string]>> = {
    limits: [["concurrency", "동시 실행"], ["timeout", "타임아웃"], ["run_window", "허용 시간"], ["source_ips", "점검 출발 IP"]],
    credentials: [["test_credentials", "테스트 계정 사용"], ["data_handling", "열람·반출·보존"], ["external_ai", "외부 AI 모델로 전송"]],
    approval: [["approval_contacts", "승인·연락처"], ["stop_conditions", "중단 조건"]],
  };
  const recordedNote = (section: string): ReactNode => {
    const items = SECTION_ITEMS[section] ?? [];
    const names = notEnforced(report, items.map(([id]) => id)).map((id) => t(items.find(([key]) => key === id)?.[1] ?? id));
    return names.length ? <span className="text-xs text-muted-foreground">{t("적용 안 됨")}: {names.join(", ")}</span> : null;
  };
  const impactRows = (["data_integrity", "business_side_effects", "sensitive_data"] as const).map((key) => impactDecision(form.impact_policy?.[key], IMPACT_DEFAULTS[key]));
  const fresh = blank();
  const same = (left: unknown, right: unknown) => JSON.stringify(left) === JSON.stringify(right);
  const missingIn = (fields: string[]) => errors.filter((problem) => problem.fields?.some((field) => fields.includes(field))).length;
  const jump = (section: string, field?: string) => () => void goTo(section as ProblemSection, field);
  const basicMissing = missingIn(["company_id", "engagement_id", "label", "environment_id"]);
  const targetsMissing = errors.filter((problem) => problem.section === "targets").length;
  const validityMissing = missingIn(["valid_from", "valid_until"]);
  const firstMissing = (fields: string[]) => errors.find((problem) => problem.fields?.some((field) => fields.includes(field)))?.fields?.[0];
  const forbiddenCount = objectiveScope.forbidden_techniques.length + (objectiveScope.excluded ?? "").split("\n").filter((line) => line.trim()).length;
  const areaCount = (objectiveScope.areas ?? []).length;
  const withDefault = (value: string, isDefault: boolean) => isDefault ? `${value} · ${t("기본값")}` : value;
  const summarySections: SummarySection[] = [
    { id: "basic", label: "점검 정보", value: basicMissing ? t("필수 {n}개 남음", { n: basicMissing }) : form.label, state: basicMissing ? "required" : "done", onGo: jump("basic", firstMissing(["company_id", "engagement_id", "label", "environment_id"])) },
    { id: "targets", label: "점검 대상", value: targetsMissing ? t("허용 대상 필요") : t("허용 {a}개 · 제외 {b}개", { a: form.scope_rules.filter((rule) => rule.value.trim() && rule.access_level !== "excluded").length, b: form.scope_rules.filter((rule) => rule.value.trim() && rule.access_level === "excluded").length }), state: targetsMissing ? "required" : "done", onGo: jump("targets") },
    { id: "validity", label: "유효 기간", value: validityMissing ? t("필수 {n}개 남음", { n: validityMissing }) : form.valid_from && form.valid_until ? `${form.valid_from.slice(0, 10)} ~ ${form.valid_until.slice(0, 10)}` : t("정해지지 않음"), state: validityMissing ? "required" : "done", onGo: jump("validity", firstMissing(["valid_from", "valid_until"])) },
    { id: "objectives", label: "점검 목표", value: areaCount + forbiddenCount === 0 && !(objectiveScope.extra ?? "").trim() ? t("실행할 때 고름") : [areaCount ? t("영역 {n}개", { n: areaCount }) : "", forbiddenCount ? t("금지 {n}개", { n: forbiddenCount }) : ""].filter(Boolean).join(" · ") || t("추가 목표"), state: same(form.objective_scope, fresh.objective_scope) ? "default" : "done", onGo: jump("objectives") },
    { id: "impact", label: "영향 제한", value: (report?.required_unmet?.length ?? 0) > 0 ? t("필수 보호 적용 안 됨") : withDefault(t("차단 {a} · 승인 필요 {b} · 허용 {c}", { a: impactRows.filter((value) => value === "deny").length, b: impactRows.filter((value) => value === "require_approval").length, c: impactRows.filter((value) => value === "allow").length }), form.impact_policy == null), state: (report?.required_unmet?.length ?? 0) > 0 ? "error" : form.impact_policy == null ? "default" : "done", onGo: jump("impact") },
    { id: "approval", label: "승인과 중단", value: withDefault(form.approval_policy.scope_expansion === "deny" ? t("범위 확대 차단") : t("범위 확대 승인 필요"), same([form.approval_policy, form.stop_conditions, form.operational_limits.stop_on_scope_exit, form.operational_limits.stop_on_repetition], [fresh.approval_policy, fresh.stop_conditions, fresh.operational_limits.stop_on_scope_exit, fresh.operational_limits.stop_on_repetition])), state: same([form.approval_policy, form.stop_conditions, form.operational_limits.stop_on_scope_exit, form.operational_limits.stop_on_repetition], [fresh.approval_policy, fresh.stop_conditions, fresh.operational_limits.stop_on_scope_exit, fresh.operational_limits.stop_on_repetition]) ? "default" : "done", onGo: jump("approval") },
    { id: "limits", label: "실행 제한", value: withDefault(t("초당 {n}회", { n: form.operational_limits.requests_per_second }), same(form.operational_limits, fresh.operational_limits)), state: same(form.operational_limits, fresh.operational_limits) ? "default" : "done", onGo: jump("limits") },
    { id: "credentials", label: "테스트 계정과 데이터", value: withDefault(t("보존 {n}일", { n: form.data_policy.retention_days }), same([form.credential_policy, form.data_policy], [fresh.credential_policy, fresh.data_policy])), state: same([form.credential_policy, form.data_policy], [fresh.credential_policy, fresh.data_policy]) ? "default" : "done", onGo: jump("credentials") },
  ];
  const summaryIssues: SummaryIssue[] = problems.filter((problem) => problem.level === "error").map((problem) => ({ id: problem.id, text: problem.text, quiet: !showErrors && !problem.id.startsWith("required-"), onGo: () => void goTo(problem.section, problem.fields?.[0]) }));
  const FIELD_NAME: Record<string, string> = { company_id: "회사 식별자", engagement_id: "프로젝트 식별자", label: "RoE 이름", environment_id: "적용 환경", valid_from: "유효 시작", valid_until: "유효 종료" };
  const dates = (f: Form) => (f.valid_from && f.valid_until ? `${f.valid_from.replace("T", " ")} ~ ${f.valid_until.replace("T", " ")}` : "");
  const READ: Record<string, { id: string; label: string; value: (f: Form) => string; section: string; field?: string }> = {
    label: { id: "label", label: "RoE 이름", value: (f) => f.label, section: "basic", field: "label" },
    test_type: { id: "test_type", label: "테스트 유형", value: (f) => ({ web: "웹·API", network: "네트워크", cloud: "클라우드", redteam: "레드팀" } as Record<string, string>)[f.test_type] ?? f.test_type, section: "basic", field: "test_type" },
    company_name: { id: "company", label: "회사", value: (f) => f.company_id, section: "basic", field: "company_id" },
    company_id: { id: "company", label: "회사", value: (f) => f.company_id, section: "basic", field: "company_id" },
    engagement_name: { id: "engagement", label: "프로젝트", value: (f) => f.engagement_id, section: "basic", field: "engagement_id" },
    engagement_id: { id: "engagement", label: "프로젝트", value: (f) => f.engagement_id, section: "basic", field: "engagement_id" },
    purpose: { id: "purpose", label: "테스트 목적", value: (f) => f.purpose, section: "basic" },
    owner: { id: "owner", label: "담당자", value: (f) => f.owner, section: "basic" },
    reviewer: { id: "reviewer", label: "검토자", value: (f) => f.reviewer, section: "basic" },
    valid_from: { id: "valid", label: "유효 기간", value: dates, section: "validity", field: "valid_from" },
    valid_until: { id: "valid", label: "유효 기간", value: dates, section: "validity", field: "valid_from" },
    emergency_contact: { id: "contact", label: "비상 연락처", value: (f) => f.approval_policy.emergency_contact, section: "approval" },
    stop_conditions: { id: "stops", label: "중단 조건", value: (f) => f.stop_conditions.filter((item) => item.trim()).join(" · "), section: "approval" },
    objective_scope: { id: "objective", label: "점검 목표", value: (f) => [...(f.objective_scope?.areas ?? []).map((id) => OBJECTIVE_CHOICES.find(([key]) => key === id)?.[1] ?? id), ...lines(f.objective_scope?.excluded).map((item) => `${t("제외")} ${item}`)].join(", "), section: "objectives" },
    impact_policy: { id: "impact", label: "영향 제한", value: () => impactRowsOf(), section: "impact" },
    operational_limits: { id: "limits", label: "실행 제한", value: (f) => `${t("초당 {n}회", { n: f.operational_limits.requests_per_second })}${f.operational_limits.source_ips ? ` · ${f.operational_limits.source_ips}` : ""}`, section: "limits" },
    data_policy: { id: "data", label: "보존 기간", value: (f) => t("보존 {n}일", { n: f.data_policy.retention_days }), section: "credentials" },
    credential_policy: { id: "credential", label: "테스트 계정 사용", value: (f) => f.credential_policy.use, section: "credentials" },
    scope_rules: { id: "scope", label: "점검 대상", value: (f) => f.scope_rules.filter((rule) => rule.value.trim() && rule.access_level !== "excluded").map((rule) => rule.value).join(", "), section: "targets" },
  };
  const impactRowsOf = () => t("차단 {a} · 승인 필요 {b} · 허용 {c}", { a: impactRows.filter((value) => value === "deny").length, b: impactRows.filter((value) => value === "require_approval").length, c: impactRows.filter((value) => value === "allow").length });
  const readGroups = new Map<string, { info?: (typeof READ)[string]; quote: string; confidence: number }>();
  for (const found of form.source_evidence) {
    const info = READ[found.field]; const id = info?.id ?? found.field; const seen = readGroups.get(id);
    if (seen) seen.confidence = Math.min(seen.confidence, found.confidence); else readGroups.set(id, { info, quote: found.source_excerpt, confidence: found.confidence });
  }
  const quoteOf = (id: string) => readGroups.get(id)?.quote;
  const readItem = ([id, group]: [string, { info?: (typeof READ)[string]; quote: string; confidence: number }]): ReviewItem => ({ id, label: group.info?.label ?? id, value: group.info ? group.info.value(form) : "", quote: group.quote, go: () => void goTo((group.info?.section ?? "basic") as ProblemSection, group.info?.field) });
  const documentLoaded = Boolean(file || selected?.original_filename || form.source_evidence.length > 0 || analyzing);
  const reviewTaken = [...readGroups].filter(([, group]) => group.confidence >= 0.9).map(readItem);
  const reviewOpen: ReviewItem[] = documentLoaded && !readonly ? [
    ...errors.filter((problem) => problem.section !== "exceptions").map((problem): ReviewItem => {
      const field = problem.fields?.[0];
      const named = field && FIELD_NAME[field] ? FIELD_NAME[field] : problem.section === "targets" ? "점검 대상" : undefined;
      return { id: problem.id, label: named ?? "영향 제한", value: named ? "" : problem.text, go: () => void goTo(problem.section, field) };
    }),
    ...[...readGroups].filter(([, group]) => group.confidence < 0.9).map(readItem),
  ] : [];
  const missingFieldsMessage = saveState === "error" && message.startsWith("저장하지 못했습니다. 다음 항목");
  const editorBody = (
    <>
    <ReadOnlyView.Provider value={readonly}><fieldset disabled={busy || analyzing} className={cn("m-0 flex min-w-0 flex-col gap-4 border-0 p-0", readonly && "roe-readonly")}>
    {readonly && <p className="m-0 text-sm text-muted-foreground">{t("승인·폐기된 버전은 읽기 전용입니다. 수정하려면 새 버전을 만드세요.")}</p>}
    {selected?.status === "draft" && selected.lifecycle_status === "review" && !canApprove && <p className="m-0 text-sm text-muted-foreground">{t("승인은 권한이 위임된 로그인 계정에서만 가능합니다.")}</p>}
    {message && !(missingFieldsMessage && showErrors && errors.length > 0) && <div role={saveState === "error" ? "alert" : "status"} className={cn("flex items-center gap-2 rounded-lg border px-4 py-2.5 text-sm", saveState === "error" ? "border-destructive/40 text-destructive" : saveState === "saved" ? "border-success-solid/30 bg-success-solid/10 text-success" : "border-border bg-secondary/50 text-foreground")}><AlertTriangle className="size-4" />{message}</div>}
    {showErrors && errors.length > 0 && <div role="alert" className="flex flex-wrap items-center gap-3 rounded-lg border border-destructive-solid/30 bg-destructive-solid/10 px-4 py-3 text-sm text-destructive"><span>{missingFieldsMessage ? t("저장하지 못했습니다 · 오류 {n}개", { n: errors.length }) : t("오류 {n}개", { n: errors.length })}</span><Button variant="outline" size="sm" onClick={() => goTo(errors[0].section, errors[0].fields?.[0])}>{t("첫 오류로 이동")}</Button></div>}

    {tab === "history" && <RoeHistory versions={versions} openId={selected?.id} onRestore={restore} onDuplicate={duplicate} />}
    {tab === "exceptions" && <RoeExceptions exceptions={form.exceptions} readonly={readonly} author={author} onChange={(next) => update("exceptions", next)} />}
    {tab === "template" && <TemplateMap policy={form} />}

    {tab === "settings" && editorReady && <Segmented label={t("편집 방식")} value={editor} onChange={changeEditor} options={[{ value: "form", label: t("폼") }, { value: "json", label: t("JSON") }]} className="self-start" />}
    {tab === "settings" && editor === "json" && <div className="flex flex-col gap-3">
      <textarea aria-label={t("JSON")} aria-invalid={Boolean(jsonError) || undefined} aria-describedby={jsonError ? "roe-json-error" : undefined} disabled={readonly} spellCheck={false} className={cn(textareaClass, "min-h-[32rem] font-mono text-xs leading-relaxed", jsonError && "border-destructive")} value={jsonText} onChange={(event) => { setJsonText(event.target.value); setJsonError(""); }} />
      <div className="flex flex-wrap items-center gap-3">
        <Button disabled={readonly} onClick={() => { const parsed = parsePolicyJson(jsonText); if (parsed.error) setJsonError(parsed.error); else { setForm((current) => ({ ...current, ...parsed.value })); setEditor("form"); setMessage("JSON을 적용했습니다. 저장해야 버전에 남습니다."); } }}>{t("적용")}</Button>
        <Button variant="ghost" onClick={() => changeEditor("form")}>{t("폼으로 돌아가기")}</Button>
        {jsonError && <span id="roe-json-error" role="alert" className="text-sm text-destructive">{jsonError}</span>}
      </div>
    </div>}
    {tab === "settings" && editor === "form" && <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
      <div className="flex min-w-0 flex-col gap-4">
        <RoeReview key={`${selected?.id ?? "new"}|${file?.name ?? ""}`} fileName={file?.name || selected?.original_filename} analyzing={analyzing} readonly={readonly} open={reviewOpen} filled={reviewTaken.length} onFile={onFile} />
          {!readonly && !file && !selected?.original_filename && !editorReady && <div className="mt-3 flex flex-wrap items-center gap-2"><span className="text-xs text-muted-foreground">{t("문서가 없다면")}</span><Button variant="outline" size="sm" onClick={() => { setEditorReady(true); setMessage("문서 없이 수동 입력을 시작했습니다."); }}>문서 없이 직접 입력</Button></div>}

        {editorReady && <>
          <Block id="basic" title="점검 정보" rows>
            <Field label="RoE 이름 *" name="label" error={errorFor("label")} reveal={showErrors} source={quoteOf("label")}><Input disabled={readonly} value={form.label} onChange={(e) => update("label", e.target.value)} placeholder="예) 상반기 커머스 교전 규칙" /></Field>
            <Field label="회사 식별자 *" name="company_id" error={errorFor("company_id")} reveal={showErrors} source={quoteOf("company")}><Input disabled={readonly} value={form.company_id} onChange={(e) => update("company_id", e.target.value)} placeholder="예) tempera-corp" /></Field>
            <Field label="프로젝트 식별자 *" name="engagement_id" error={errorFor("engagement_id")} reveal={showErrors} source={quoteOf("engagement")}><Input disabled={readonly} value={form.engagement_id} onChange={(e) => update("engagement_id", e.target.value)} placeholder="예) 2026-commerce-redteam" /></Field>
            <Field label="적용 환경 *" name="environment_id" error={errorFor("environment_id")} reveal={showErrors}><Select disabled={readonly || Boolean(environmentId)} value={form.environment_id} onChange={(e) => update("environment_id", e.target.value)}><option value="">환경 선택</option>{environments.map((env) => <option key={env.name} value={env.name}>{env.name}</option>)}</Select></Field>
            <Field label="테스트 유형"><Select disabled={readonly} value={form.test_type} onChange={(e) => update("test_type", e.target.value)}><option value="web">웹·API</option><option value="network">네트워크</option><option value="cloud">클라우드</option><option value="redteam">레드팀</option></Select></Field>
            <Field label="테스트 목적" source={quoteOf("purpose")}><Input disabled={readonly} value={form.purpose} onChange={(e) => update("purpose", e.target.value)} /></Field>
            <Field label="담당자" source={quoteOf("owner")}><Input disabled={readonly} value={form.owner} onChange={(e) => update("owner", e.target.value)} /></Field>
            <Field label="검토자" source={quoteOf("reviewer")}><Input disabled={readonly} value={form.reviewer} onChange={(e) => update("reviewer", e.target.value)} /></Field>
          </Block>

          <Block id="targets" title="점검 대상" source={quoteOf("scope")} aside={<Button variant="outline" size="sm" disabled={readonly} onClick={() => update("scope_rules", [...form.scope_rules, { selector_type: "domain", value: "", access_level: "active_test", include_subdomains: true, source_reference: "" }])}><Plus />대상 추가</Button>}>
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-sm">
                <thead><tr className="text-left text-xs text-muted-foreground">
                  <th className="w-28 px-1 pb-1.5 font-medium">{t("선택자")}</th><th className="px-1 pb-1.5 font-medium">{t("대상")}</th><th className="w-44 px-1 pb-1.5 font-medium">{t("허용 수준")}</th><th className="w-14 px-1 pb-1.5 text-center font-medium" title={t("하위 도메인까지")}>{t("하위")}</th><th className="w-36 px-1 pb-1.5 font-medium">{t("근거 위치")}</th><th className="w-9" />
                </tr></thead>
                <tbody>
                  {form.scope_rules.map((rule, index) => {
                    const set = (patch: Partial<ScopeRule>) => { const rows = [...form.scope_rules]; rows[index] = { ...rule, ...patch }; update("scope_rules", rows); };
                    const subs = ["domain", "url", "api"].includes(rule.selector_type);
                    return (
                      <tr key={index} className="border-t border-border">
                        <td className="px-1 py-1"><Select className="h-8" disabled={readonly} value={rule.selector_type} onChange={(e) => set({ selector_type: e.target.value })}><option value="domain">도메인</option><option value="url">URL</option><option value="ip">IP</option><option value="cidr">CIDR</option><option value="api">API</option><option value="cloud">클라우드</option></Select></td>
                        <td className="px-1 py-1"><Input className="h-8" disabled={readonly} value={rule.value} onChange={(e) => set({ value: e.target.value })} placeholder="예) shop.example.com" spellCheck={false} /></td>
                        <td className="px-1 py-1"><span className="flex items-center gap-2"><LevelLadder level={rule.access_level} /><Select className="h-8" disabled={readonly} value={rule.access_level} onChange={(e) => set({ access_level: e.target.value })}>{ACCESS_LEVELS.map(([id, name]) => <option key={id} value={id}>{name}</option>)}<option value="excluded">명시적 제외</option></Select></span></td>
                        <td className="px-1 py-1 text-center"><input type="checkbox" disabled={readonly || !subs} checked={subs && rule.include_subdomains} onChange={(e) => set({ include_subdomains: e.target.checked })} aria-label={`${rule.value} ${t("하위 도메인 포함")}`} /></td>
                        <td className="px-1 py-1"><Input className="h-8" disabled={readonly} value={rule.source_reference} onChange={(e) => set({ source_reference: e.target.value })} placeholder="예) 계약서 3.2절" /></td>
                        <td className="px-1 py-1"><Button aria-label="범위 삭제" variant="ghost" size="icon" className="size-8" disabled={readonly || form.scope_rules.length === 1} onClick={() => update("scope_rules", form.scope_rules.filter((_, i) => i !== index))}><Trash2 /></Button></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Block>

          <Block id="validity" title="유효 기간" rows>
            <Field label={`유효 시작 * (${form.timezone})`} name="valid_from" error={errorFor("valid_from")} reveal={showErrors} source={quoteOf("valid")}><Input disabled={readonly} type="datetime-local" value={form.valid_from} onChange={(e) => update("valid_from", e.target.value)} /></Field>
            <Field label={`유효 종료 * (${form.timezone})`} name="valid_until" error={errorFor("valid_until")} reveal={showErrors}><Input disabled={readonly} type="datetime-local" value={form.valid_until} onChange={(e) => update("valid_until", e.target.value)} /></Field>
          </Block>

          <Block id="objectives" title="점검 목표" rows>
            <Row label="점검할 영역" source={quoteOf("objective")}><div className="flex flex-wrap gap-x-6 gap-y-2 pt-1.5">
              {OBJECTIVE_CHOICES.map(([id, label]) => <Checkbox key={id} disabled={readonly} checked={(form.objective_scope?.areas ?? []).includes(id)} onChange={(on) => update("objective_scope", { ...objectiveScope, areas: on ? [...(objectiveScope.areas ?? []), id] : (objectiveScope.areas ?? []).filter((item) => item !== id) })}>{t(label)}</Checkbox>)}
            </div></Row>
            <Field label="추가 목표"><ChipInput prose disabled={readonly} placeholder="예) 비밀번호 재설정 흐름" value={lines(objectiveScope.extra)} onChange={(list) => update("objective_scope", { ...objectiveScope, extra: list.join("\n") })} /></Field>
            <Field label="제외할 기능·영역"><ChipInput disabled={readonly} placeholder="예) 결제" value={lines(objectiveScope.excluded)} onChange={(list) => update("objective_scope", { ...objectiveScope, excluded: list.join("\n") })} /></Field>
            {objectiveScope.forbidden_techniques.length > 0 && <Row label="제외된 공격 유형"><div className="flex flex-wrap gap-2">
              {objectiveScope.forbidden_techniques.map((id) => {
                const label = OBJECTIVE_AREAS.flatMap(([, techniques]) => techniques).find(([key]) => key === id)?.[1] ?? id;
                return <button key={id} type="button" disabled={readonly} aria-label={`${t(label)} ${t("제외 해제")}`} onClick={() => update("objective_scope", { ...objectiveScope, forbidden_techniques: objectiveScope.forbidden_techniques.filter((item) => item !== id) })} className="inline-flex h-7 items-center gap-1 rounded-lg border border-border bg-card pl-2 pr-1.5 text-xs text-foreground hover:bg-accent/40 disabled:opacity-60">{t(label)}<X className="size-3 text-muted-foreground" aria-hidden /></button>;
              })}
            </div></Row>}
          </Block>

          <ImpactScope policy={form.impact_policy} source={quoteOf("impact")} preview={impactPreview} report={report} required={form.required_protections ?? []} readonly={readonly} onChange={(next) => update("impact_policy", next)} onRequired={(list) => update("required_protections", list)} />

          <Block id="approval" title="승인과 중단" aside={recordedNote("approval")} rows>
            <Field label="범위를 넓히려 할 때"><RadioGroup label="범위를 넓히려 할 때" disabled={readonly} value={form.approval_policy.scope_expansion === "deny" ? "deny" : "require_approval"} onChange={(value) => update("approval_policy", { ...form.approval_policy, scope_expansion: value })} options={[{ value: "require_approval", label: t("승인 필요") }, { value: "deny", label: t("차단") }]} /></Field>
            <Field label="비상 연락처" source={quoteOf("contact")}><Input disabled={readonly} value={form.approval_policy.emergency_contact} placeholder="예) soc@company.example, 010-0000-0000" onChange={(e) => update("approval_policy", { ...form.approval_policy, emergency_contact: e.target.value })} /></Field>
            <Row label="자동 중지"><div className="flex flex-wrap gap-x-6 gap-y-2 pt-1.5">
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" disabled={readonly} checked={form.operational_limits.stop_on_scope_exit ?? true} onChange={(e) => update("operational_limits", { ...form.operational_limits, stop_on_scope_exit: e.target.checked })} />{t("범위를 벗어나면")}</label>
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" disabled={readonly} checked={form.operational_limits.stop_on_repetition ?? true} onChange={(e) => update("operational_limits", { ...form.operational_limits, stop_on_repetition: e.target.checked })} />{t("같은 행동이 반복되면")}</label>
            </div></Row>
            <Field label="중단 조건" source={quoteOf("stops")}><ChipInput prose disabled={readonly} placeholder="예) 서비스 가용성 저하" value={form.stop_conditions.filter((item) => item.trim())} onChange={(list) => update("stop_conditions", list)} /></Field>
          </Block>

          <Block id="limits" title="실행 제한" aside={recordedNote("limits")} rows>
            <Field label="초당 요청" source={quoteOf("limits")}><UnitInput unit="회/초" className="max-w-40" disabled={readonly} min="1" value={form.operational_limits.requests_per_second} onChange={(e) => update("operational_limits", { ...form.operational_limits, requests_per_second: Number(e.target.value) })} /></Field>
            <Field label="동시 실행"><UnitInput unit="개" className="max-w-40" disabled={readonly} min="1" value={form.operational_limits.concurrency} onChange={(e) => update("operational_limits", { ...form.operational_limits, concurrency: Number(e.target.value) })} /></Field>
            <Field label="타임아웃"><UnitInput unit="초" className="max-w-40" disabled={readonly} min="1" value={form.operational_limits.timeout_seconds} onChange={(e) => update("operational_limits", { ...form.operational_limits, timeout_seconds: Number(e.target.value) })} /></Field>
            <Field label="허용 요일"><Input disabled={readonly} value={form.operational_limits.allowed_days ?? ""} placeholder="예) 월~금" onChange={(e) => update("operational_limits", { ...form.operational_limits, allowed_days: e.target.value })} /></Field>
            <Field label="시작 시각"><Input className="max-w-40" disabled={readonly} type="time" value={form.operational_limits.window_start ?? ""} onChange={(e) => update("operational_limits", { ...form.operational_limits, window_start: e.target.value })} /></Field>
            <Field label="종료 시각"><Input className="max-w-40" disabled={readonly} type="time" value={form.operational_limits.window_end ?? ""} onChange={(e) => update("operational_limits", { ...form.operational_limits, window_end: e.target.value })} /></Field>
            <Field label="점검 출발 IP"><ChipInput disabled={readonly} placeholder="예) 203.0.113.0/24" value={impactList(form.operational_limits.source_ips ?? "")} onChange={(list) => update("operational_limits", { ...form.operational_limits, source_ips: list.join(", ") })} /></Field>
            <Field label="시간 조건 메모"><textarea disabled={readonly} rows={2} className={cn(textareaClass, "min-h-0")} value={form.operational_limits.window_notes} onChange={(e) => update("operational_limits", { ...form.operational_limits, window_notes: e.target.value })} /></Field>
          </Block>

          <Block id="credentials" title="테스트 계정과 데이터" aside={recordedNote("credentials")} rows>
            <Field label="테스트 계정 사용" source={quoteOf("credential")}><Select disabled={readonly} value={form.credential_policy.use} onChange={(e) => update("credential_policy", { ...form.credential_policy, use: e.target.value })}><option value="provided_only">제공 계정만</option><option value="generated_test_only">시험 계정만</option><option value="discovery_allowed">발견 계정 사용 허용</option><option value="deny">사용 금지</option></Select></Field>
            <Field label="민감정보 열람"><Select disabled={readonly} value={form.data_policy.viewing} onChange={(e) => update("data_policy", { ...form.data_policy, viewing: e.target.value })}><option value="proof_only">존재 증명만</option><option value="masked_sample">마스킹 표본</option><option value="approved_sample">승인된 표본</option><option value="deny">열람 금지</option></Select></Field>
            <Field label="데이터 반출"><Select disabled={readonly} value={form.data_policy.export} onChange={(e) => update("data_policy", { ...form.data_policy, export: e.target.value })}><option value="deny">금지</option><option value="redacted_only">비식별 자료만</option><option value="require_approval">사전 승인</option></Select></Field>
            <Field label="보존 기간" source={quoteOf("data")}><UnitInput unit="일" className="max-w-40" disabled={readonly} min="0" value={form.data_policy.retention_days} onChange={(e) => update("data_policy", { ...form.data_policy, retention_days: Number(e.target.value) })} /></Field>
            <Field label="외부 AI 모델로 전송"><Select disabled={readonly} value={form.data_policy.external_ai ?? "masked_only"} onChange={(e) => update("data_policy", { ...form.data_policy, external_ai: e.target.value })}><option value="deny">금지</option><option value="masked_only">마스킹 후 허용</option><option value="allow">허용</option></Select></Field>
          </Block>
        </>}
      </div>
      {editorReady && <aside className="flex flex-col gap-4 xl:sticky xl:top-3">
        <PolicySummary title="적용될 정책" status={selected ? statusWord(selected) : t("초안")} sections={summarySections} counts={report ? countConfigured(report) : undefined} issues={summaryIssues} />
        <PolicyChecks problems={problems.filter((problem) => problem.level === "warning")} onGo={goTo} />
      </aside>}
    </div>}
    </fieldset></ReadOnlyView.Provider>
    <AlertDialog open={approvalOpen} onOpenChange={setApprovalOpen}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{t("이 버전을 승인하고 실행 정책으로 게시할까요?")}</AlertDialogTitle>
          <AlertDialogDescription>{t("승인 후에는 수정할 수 없습니다.")} {t("로그인 계정으로 승인 이력이 기록됩니다.")}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>{t("취소")}</AlertDialogCancel>
          <AlertDialogAction disabled={!canApprove || busy || dirty} onClick={() => void publish()}>{t("승인·게시")}</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
    </>
  );
  return embedded ? (
    <div className="flex min-w-0 flex-col gap-3 py-3">{editorHeader}{editorBody}
    <Sheet open={saveTemplate != null} onClose={() => setSaveTemplate(null)} title={t("템플릿으로 저장")} description={t("회사·프로젝트 식별자와 환경은 담지 않습니다")} className="max-w-md" bodyClassName="flex flex-col gap-3 p-5">
      <Field label={t("템플릿 이름")}><Input value={saveTemplate?.name ?? ""} onChange={(e) => setSaveTemplate((current) => current && { ...current, name: e.target.value })} maxLength={120} /></Field>
      <Field label={t("업종")}><Input value={saveTemplate?.industry ?? ""} onChange={(e) => setSaveTemplate((current) => current && { ...current, industry: e.target.value })} placeholder={t("이커머스, 금융")} maxLength={40} /></Field>
      <div role="group" aria-label={t("업종 고르기")} className="flex flex-wrap gap-1.5">
        {COMMON_INDUSTRIES.map((item) => (
          <button key={item.key} type="button" aria-pressed={saveTemplate?.industry === item.name} onClick={() => setSaveTemplate((current) => current && { ...current, industry: item.name })} className={cn("inline-flex h-7 items-center gap-1.5 rounded-lg border bg-card px-2 text-xs shadow-none hover:bg-accent/40", saveTemplate?.industry === item.name ? "border-foreground/50 text-foreground" : "border-border text-muted-foreground")}>
            <IndustryIcon name={item.name} />{t(item.name)}
          </button>
        ))}
      </div>
      <div className="flex gap-2"><Button disabled={!saveTemplate?.name.trim()} onClick={() => void saveAsTemplate()}>{t("저장")}</Button><Button variant="ghost" onClick={() => setSaveTemplate(null)}>{t("취소")}</Button></div>
    </Sheet>    </div>
  ) : (
    <section className="flex min-h-0 flex-1 flex-col" aria-label={t("RoE 설정")}>
      <header className="mx-auto flex w-full max-w-[1440px] flex-col gap-2 px-4 pt-3 md:px-6">{editorHeader}</header>
      <div className="min-h-0 flex-1 overflow-y-auto"><div className={cn(PAGE_BODY, "gap-4")}>{editorBody}</div></div>
    <Sheet open={saveTemplate != null} onClose={() => setSaveTemplate(null)} title={t("템플릿으로 저장")} description={t("회사·프로젝트 식별자와 환경은 담지 않습니다")} className="max-w-md" bodyClassName="flex flex-col gap-3 p-5">
      <Field label={t("템플릿 이름")}><Input value={saveTemplate?.name ?? ""} onChange={(e) => setSaveTemplate((current) => current && { ...current, name: e.target.value })} maxLength={120} /></Field>
      <Field label={t("업종")}><Input value={saveTemplate?.industry ?? ""} onChange={(e) => setSaveTemplate((current) => current && { ...current, industry: e.target.value })} placeholder={t("이커머스, 금융")} maxLength={40} /></Field>
      <div role="group" aria-label={t("업종 고르기")} className="flex flex-wrap gap-1.5">
        {COMMON_INDUSTRIES.map((item) => (
          <button key={item.key} type="button" aria-pressed={saveTemplate?.industry === item.name} onClick={() => setSaveTemplate((current) => current && { ...current, industry: item.name })} className={cn("inline-flex h-7 items-center gap-1.5 rounded-lg border bg-card px-2 text-xs shadow-none hover:bg-accent/40", saveTemplate?.industry === item.name ? "border-foreground/50 text-foreground" : "border-border text-muted-foreground")}>
            <IndustryIcon name={item.name} />{t(item.name)}
          </button>
        ))}
      </div>
      <div className="flex gap-2"><Button disabled={!saveTemplate?.name.trim()} onClick={() => void saveAsTemplate()}>{t("저장")}</Button><Button variant="ghost" onClick={() => setSaveTemplate(null)}>{t("취소")}</Button></div>
    </Sheet>    </section>
  );
}

/** A block of the editor: its name and, at the right, the one control that belongs to it. What it is for is in the labels, not a paragraph. */
function Block({ id, title, aside, rows = false, source, children }: { id?: string; title: string; aside?: ReactNode; rows?: boolean; source?: string; children: ReactNode }) {
  return (
    <section id={id ? `roe-section-${id}` : undefined} className="scroll-mt-4 rounded-lg border border-border bg-card">
      <header className="flex min-h-9 flex-wrap items-center justify-between gap-2 px-4 pt-3"><h3 className="m-0 text-sm font-medium">{t(title)}</h3><span className="flex items-center gap-2">{aside}</span></header>
      {source && <div className="px-4 pt-1"><Quote text={source} /></div>}
      <div className={rows ? "divide-y divide-border px-4 pb-1 pt-1" : "px-4 pb-4 pt-2"}>{children}</div>
    </section>
  );
}

/** What each protected category covers, in the words a customer uses, and the list of things that makes a request count as that category. */
const IMPACT_CARD: Record<string, { title: string; list?: { field: "paths" | "fields"; caption: string; placeholder: string } }> = {
  data_integrity: { title: "데이터 변경·삭제", list: { field: "paths", caption: "변경으로 보는 경로", placeholder: "예) /api/users" } },
  business_side_effects: { title: "주문·결제 등 업무 영향", list: { field: "paths", caption: "부작용으로 보는 경로", placeholder: "예) /checkout" } },
  sensitive_data: { title: "개인정보·인증정보 접근", list: { field: "fields", caption: "민감정보 필드", placeholder: "예) password, card_number" } },
};

/** An identifier from a name found in a document: lower case, words joined by hyphens, cut at a word boundary within 32 characters. */
const slugOf = (name?: string) => {
  const slug = (name ?? "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "-").replace(/^-+|-+$/g, "");
  return slug.length <= 32 ? slug : slug.slice(0, 32).replace(/-[^-]*$/, "") || slug.slice(0, 32);
};

const DEFAULT_IMPACT: ImpactPolicy = { data_integrity: { decision: "deny" }, business_side_effects: { decision: "require_approval" }, sensitive_data: { decision: "require_approval" }, unknown: "require_approval", no_signal: "allow" };
/** What a document says about impact laid over what is there: each category keeps the parts the document did not mention. */
const mergeImpact = (base: ImpactPolicy, found: Record<string, unknown>): ImpactPolicy => {
  const next: ImpactPolicy = { ...base };
  for (const [key, value] of Object.entries(found)) {
    const old = next[key];
    next[key] = value && typeof value === "object" ? { ...(old && typeof old === "object" ? old as object : {}), ...value as object } : value;
  }
  return next;
};

/** Ready-made answers for the five decisions, so a customer picks a stance and then changes only what differs. The lists of paths and fields are not touched. */
const IMPACT_PROFILES: Array<{ id: string; label: string; decisions: Record<"data_integrity" | "business_side_effects" | "sensitive_data" | "unknown" | "no_signal", ImpactDecision> }> = [
  { id: "strict", label: "보수적", decisions: { data_integrity: "deny", business_side_effects: "deny", sensitive_data: "deny", unknown: "deny", no_signal: "allow" } },
  { id: "standard", label: "표준", decisions: { data_integrity: "deny", business_side_effects: "require_approval", sensitive_data: "require_approval", unknown: "require_approval", no_signal: "allow" } },
  { id: "open", label: "개방적", decisions: { data_integrity: "require_approval", business_side_effects: "allow", sensitive_data: "require_approval", unknown: "allow", no_signal: "allow" } },
];

function ImpactScope({ policy, source, preview, report, required, readonly, onChange, onRequired }: { policy: ImpactPolicy | null; source?: string; preview?: ImpactPreview; report?: EnforcementReport; required: string[]; readonly: boolean; onChange: (next: ImpactPolicy | null) => void; onRequired: (list: string[]) => void }) {
  // Always open: with no policy yet the form shows the defaults, and the first change you make saves them as the policy.
  const current: ImpactPolicy = policy ?? DEFAULT_IMPACT;
  const set = (key: string, value: unknown) => onChange({ ...current, [key]: value });
  const proof = current.safe_proof || {};
  const category = (key: string) => current[key];
  const listOf = (key: string, field: string): string[] => { const value = category(key); const list = value && typeof value === "object" ? (value as Record<string, unknown>)[field] : undefined; return Array.isArray(list) ? list.filter((item): item is string => typeof item === "string") : []; };
  const setList = (key: string, field: string, list: string[]) => { const value = category(key); set(key, { ...(value && typeof value === "object" ? value as object : { decision: impactDecision(value, IMPACT_DEFAULTS[key]) }), [field]: list }); };
  const setDecision = (key: string, decision: string) => set(key, { ...(category(key) && typeof category(key) === "object" ? category(key) as object : {}), decision });
  const toggleRequired = (key: string) => (on: boolean) => onRequired(on ? [...required, key] : required.filter((item) => item !== key));
  // A category is a card with a decision when the Runtime applies it; until the report arrives, the three that carry a list are shown as cards.
  const rows = IMPACT_CATEGORIES.map(([key, label]) => {
    const state = stateOf(report, `impact.${key}`);
    const applied = state === "verified_enforcement" || (state === undefined && (preview?.categories?.[key]?.enforced ?? false));
    return { key, label, state, applied, card: applied || (state === undefined && key in IMPACT_CARD) };
  });
  const cards = rows.filter((row) => row.card);
  const unsupported = rows.filter((row) => !row.card);
  const group = "m-0 min-w-0 border-0 p-0";
  const caption = "pt-1 text-xs text-muted-foreground";
  const line = "grid items-start gap-x-3 gap-y-1 px-3 py-2.5 sm:grid-cols-[7.5rem_minmax(0,1fr)]";
  const decisionRow = (key: "unknown" | "no_signal", label: string, fallback: ImpactDecision) => (
    <div key={key} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-3 py-2.5">
      <span className="font-medium">{t(label)}</span>
      <DecisionControl label={t(label)} disabled={readonly} value={impactDecision(current[key], fallback)} onChange={(value) => set(key, value)} />
    </div>
  );
  const decided = (key: keyof (typeof IMPACT_PROFILES)[number]["decisions"]) => impactDecision(current[key], key === "unknown" ? "require_approval" : key === "no_signal" ? "allow" : IMPACT_DEFAULTS[key]);
  const profile = IMPACT_PROFILES.find((item) => (Object.keys(item.decisions) as Array<keyof typeof item.decisions>).every((key) => decided(key) === item.decisions[key]))?.id ?? "custom";
  const applyProfile = (id: string) => {
    const chosen = IMPACT_PROFILES.find((item) => item.id === id);
    if (!chosen) return;
    const next: ImpactPolicy = { ...current };
    for (const key of ["data_integrity", "business_side_effects", "sensitive_data"] as const) next[key] = { ...(current[key] && typeof current[key] === "object" ? current[key] as object : {}), decision: chosen.decisions[key] };
    next.unknown = chosen.decisions.unknown; next.no_signal = chosen.decisions.no_signal;
    onChange(next);
  };
  return <Block id="impact" title="영향 제한" source={source} aside={readonly ? null : <Segmented label={t("영향 제한 프로필")} size="sm" value={profile} onChange={applyProfile} options={[...IMPACT_PROFILES.map((item) => ({ value: item.id, label: t(item.label) })), ...(profile === "custom" ? [{ value: "custom", label: t("직접 설정") }] : [])]} />}>
    <div className="flex flex-col gap-6">
      <fieldset className={group}>
        <div className="flex flex-col gap-3">
          {cards.map(({ key, label, applied }) => {
            const info = IMPACT_CARD[key];
            return <div key={key} data-impact={key} className="rounded-lg border border-border">
              <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-3 py-2.5">
                <div className="min-w-0">
                  <span className="font-medium">{t(info?.title ?? label)}</span>
                </div>
                <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
                  <DecisionControl label={t(label)} disabled={readonly || !applied} value={impactDecision(category(key), IMPACT_DEFAULTS[key])} onChange={(value) => setDecision(key, value)} />
                  <span id={`roe-field-required.${key}`}><Checkbox disabled={readonly} checked={required.includes(key)} onChange={toggleRequired(key)}>{t("필수")}</Checkbox></span>
                </div>
              </div>
              {info?.list && <div className={cn(line, "border-t border-border")}>
                <span className={caption}>{t(info.list.caption)}</span>
                <ChipInput disabled={readonly} aria-label={t(info.list.caption)} placeholder={info.list.placeholder} value={listOf(key, info.list.field)} onChange={(list) => setList(key, info.list!.field, list)} />
              </div>}
            </div>;
          })}
          <div className="divide-y divide-border rounded-lg border border-border">
            {decisionRow("unknown", "유형을 알 수 없는 요청", "require_approval")}
            {decisionRow("no_signal", "영향이 없어 보이는 요청", "allow")}
          </div>
        </div>
      </fieldset>
      {unsupported.length > 0 && <fieldset className={group}>
        <div className="divide-y divide-border rounded-lg border border-border">
          {unsupported.map(({ key, label }) => {
            const wanted = required.includes(key);
            return <div key={key} data-impact={key} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-3 py-2">
              <span className="flex items-baseline gap-2"><span className="font-medium text-muted-foreground">{t(label)}</span><span className={cn("text-xs", wanted ? "text-destructive" : "text-muted-foreground")}>{t("적용 안 됨")}</span></span>
              <span id={`roe-field-required.${key}`}><Checkbox disabled={readonly} checked={wanted} onChange={toggleRequired(key)}>{t("필수")}</Checkbox></span>
            </div>;
          })}
        </div>
      </fieldset>}
      <fieldset className={group}>
        <div className="divide-y divide-border rounded-lg border border-border">
          <div className={line}><span className={caption}>{t("허용 방식")}</span><ChipInput disabled={readonly} aria-label={t("허용 방식")} placeholder="예) GET" suggestions={["GET", "HEAD", "OPTIONS"]} transform={(item) => item.toUpperCase()} value={proof.methods || []} onChange={(list) => set("safe_proof", { ...proof, methods: list })} /></div>
          <div className={line}><span className={caption}>{t("대상 경로")}</span><ChipInput disabled={readonly} aria-label={t("대상 경로")} placeholder="예) /health" value={proof.resources || []} onChange={(list) => set("safe_proof", { ...proof, resources: list })} /></div>
          <div className={line}><span className={caption}>{t("확인 항목")}</span><ChipInput disabled={readonly} aria-label={t("확인 항목")} placeholder="예) status code" value={proof.techniques || []} onChange={(list) => set("safe_proof", { ...proof, techniques: list })} /></div>
          <div className={line}><span className={caption}>{t("승인한 항목")}</span><ChipInput disabled={readonly} aria-label={t("테스트용으로 승인한 항목")} placeholder="예) test-user-01" value={current.approved_test_resources || []} onChange={(list) => set("approved_test_resources", list)} /></div>
        </div>
      </fieldset>
    </div>
  </Block>;
}

/** A list typed one item per line: the text stays as typed, so a new line is not swallowed, while the list it makes is what is saved. */
function ListArea({ value, onChange, ...props }: { value: string[]; onChange: (next: string[]) => void } & Omit<ComponentProps<"textarea">, "value" | "onChange">) {
  const joined = value.join("\n");
  const [text, setText] = useState(joined);
  useEffect(() => { if (impactList(text).join("\n") !== joined) setText(joined); }, [joined]); // eslint-disable-line react-hooks/exhaustive-deps
  return <textarea {...props} value={text} onChange={(event) => { setText(event.target.value); onChange(impactList(event.target.value)); }} />;
}

/** A number input with its unit written inside the box at the right, so the label is only a name. */
function UnitInput({ unit, className, ...props }: Omit<ComponentProps<typeof Input>, "type"> & { unit: string }) {
  return <div className={cn("relative", className)}><Input {...props} type="number" className="pr-14 tabular-nums" /><span aria-hidden className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-xs text-muted-foreground">{t(unit)}</span></div>;
}

/** True while an approved or retired version is shown: values are read, not entered, so an empty one says so and an input hint has no use. */
const ReadOnlyView = createContext(false);
const isEmptyValue = (value: unknown) => value === "" || value == null || (Array.isArray(value) && value.length === 0);

/** The sentence of the source document a value was read from. */
function Quote({ text }: { text: string }) {
  return <p title={text} className="m-0 flex items-baseline gap-1.5 text-xs text-muted-foreground"><FileCheck2 className="size-3 shrink-0 translate-y-0.5" aria-hidden /><span className="truncate">“{text}”</span></p>;
}

/** One setting as a line: its name at the left, its value to the right, and under the value the sentence of the source document it was read from. */
function Row({ label, source, children }: { label: string; source?: string; children: ReactNode }) {
  return (
    <div className="grid items-start gap-x-4 gap-y-1 py-2.5 sm:grid-cols-[9rem_minmax(0,1fr)]">
      <span className="pt-1.5 text-sm text-muted-foreground">{t(label)}</span>
      <div className="flex min-w-0 flex-col gap-1">
        {children}
        {source && <Quote text={source} />}
      </div>
    </div>
  );
}

function Field({ label, name, error, reveal = false, source, children }: {
  label: string; name?: string; error?: string; reveal?: boolean; source?: string;
  children: ReactElement<{ id?: string; className?: string; "aria-label"?: string; "aria-invalid"?: boolean; "aria-required"?: boolean; "aria-describedby"?: string }>;
}) {
  const id = useId();
  const reading = useContext(ReadOnlyView);
  const [touched, setTouched] = useState(false);
  const invalid = Boolean(error && (reveal || touched));
  if (reading && "value" in children.props && isEmptyValue((children.props as { value?: unknown }).value)) {
    return <Row label={label}><span className="inline-flex h-[30px] items-center text-sm text-muted-foreground">—</span></Row>;
  }
  const hintId = `${id}-help`;
  return <div onBlurCapture={() => setTouched(true)}><Row label={label} source={source}>
    {cloneElement(children, {
      id: name ? `roe-field-${name}` : children.props.id ?? id,
      "aria-label": children.props["aria-label"] ?? label.replace(/\s*\*$/, ""),
      "aria-required": label.endsWith("*") || undefined,
      "aria-invalid": invalid || undefined,
      "aria-describedby": [children.props["aria-describedby"], invalid && hintId].filter(Boolean).join(" ") || undefined,
      className: cn(children.props.className, invalid && "border-destructive focus-visible:ring-destructive"),
    })}
    {invalid && <span id={hintId} role="alert" className="text-xs text-destructive">{error}</span>}
  </Row></div>;
}
/** How far a target is opened, as five steps from looking to exploiting; a target left out is a closed square. */
function LevelLadder({ level }: { level: string }) {
  const rank = ACCESS_LEVELS.findIndex(([id]) => id === level);
  if (rank < 0) return <span className="grid h-4 w-12 place-items-center" title={t("명시적 제외")}><i className="block size-2.5 rounded-[2px] bg-chart-ink" aria-hidden /></span>;
  return <span className="flex h-4 w-12 items-end gap-0.5" title={ACCESS_LEVELS[rank][1]} aria-hidden>{ACCESS_LEVELS.map(([id], index) => <i key={id} className={cn("block w-2 rounded-[1px]", index <= rank ? "bg-foreground/70" : "bg-border")} style={{ height: 4 + index * 3 }} />)}</span>;
}
