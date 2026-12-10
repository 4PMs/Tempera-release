import re
from typing import Any, Literal

from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator


class AdhocSpec(BaseModel):
    """A Run defined by the operator instead of a predefined scenario: what to look for, and the assets in and out of scope."""
    goal: str = Field(min_length=1, max_length=2000)
    assets: list[str] = Field(min_length=1, max_length=32)
    forbidden: list[str] = Field(default_factory=list, max_length=32)


class ObjectiveSpec(BaseModel):
    """One customer objective: what it is, the Coverage it needs, and when it counts as complete."""

    goal: str = Field(min_length=1, max_length=400)
    coverage: list[str] = Field(default_factory=list, max_length=32)
    preset: Literal["exposure-review"] | None = None
    completion_conditions: list[str] = Field(default_factory=list, max_length=16)
    asset_scope: list[str] = Field(default_factory=list, max_length=16)


class MobileRunSpec(BaseModel):
    """Console-safe mobile Run selection; ADB enrollment stays on the connector host."""

    device_ref: str = Field(pattern=r"^android-[a-f0-9]{16}$")
    package_name: str = Field(
        pattern=r"^[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+$"
    )
    # Presentation-only option.  The agent still accepts it only when the
    # connector enrollment separately authorizes an emulator capture; it is
    # never a permission to access a physical device or to automate the app.
    live_preview: bool = False
    # A recheck may name only a candidate emitted by the read-only Android
    # adapter.  It is not a free-form command and never changes the app.
    verification_candidate_id: Literal[
        "mobile-allow-backup-review",
        "mobile-debuggable-review",
        "mobile-exported-component-review",
        "mobile-target-sdk-review",
        "mobile-client-side-secret-guard-review",
    ] | None = None


class RunConfig(BaseModel):
    lab_version: Literal["v1", "v2", "v3"] = "v1"
    # A predefined scenario is optional. ARTEX-style runs can be started from
    # the target address and initial instruction alone; the validator below
    # turns those requests into an ad-hoc run.
    scenario: str = ""
    adhoc: AdhocSpec | None = None
    agent_id: Literal["tempera"] = "tempera"
    # Empty only for a quick-Run draft (nothing chosen yet); every other start refuses a Run without a model.
    model: str = ""
    provider: str | None = None
    # One-time provider key typed for this Run. Never dumped, stored, audited or logged: only start_batch hands it to the Coordinator.
    provider_api_key: SecretStr | None = Field(default=None, exclude=True, repr=False, min_length=8, max_length=512)
    environment: str | None = None
    target_mode: Literal["managed", "custom"] = "managed"
    run_profile: Literal["assessment", "benchmark"] = "assessment"
    # HTTP execution mode is explicit: active_test permits the Agent's
    # approved non-destructive POST/PUT/PATCH/DELETE probes on local labs.
    http_test_mode: Literal["read_only", "active_test"] = "read_only"
    exhaustive_assessment: bool = False
    minimum_endpoints: int | None = Field(default=None, ge=1, le=256)
    required_assessment_areas: list[str] = Field(default_factory=list, max_length=8)
    require_active_test_probes: bool = False
    required_active_test_methods: list[Literal["POST", "PUT", "PATCH"]] = Field(default_factory=list, max_length=3)
    # Deterministic status/headers-only probes. When enabled the console emits
    # an explicit bounded scenario instead of asking the LLM to choose HTTP
    # methods (so a requested HEAD can never be silently upgraded to GET).
    http_metadata_only: bool = False
    http_metadata_method: Literal["GET", "HEAD", "OPTIONS"] = "HEAD"
    http_metadata_paths: list[str] = Field(default_factory=lambda: ["/"], max_length=8)
    agent_runtime: Literal["tempera_agent"] = "tempera_agent"
    # How the Tempera Agent works one Run: one planner (single) or a Planner that sets each intent and a Worker that turns it into the action.
    planner_mode: Literal["single", "planner_worker"] = "single"
    prompt_id: str | None = None
    initial_instruction: str | None = Field(default=None, min_length=1, max_length=4000)
    target_id: str | None = None
    attacker_id: str | None = None
    upstream: str | None = None
    target: str | None = None
    target_url: str | None = None
    # A mobile Run identifies only the locally enrolled device reference and
    # one approved package. The raw ADB serial is never a Console field.
    mobile: MobileRunSpec | None = None
    policy: str | None = None
    # Approved engagement RoE to bind to this Run. The console stores the
    # resulting immutable snapshot in the Coordinator request contract.
    roe_id: int | None = Field(default=None, ge=1)
    # A company-agnostic default guardrail level, applied regardless of what policy (if any) the scenario
    # itself carries. The three levels are mutually exclusive by construction: a Run has at most one.
    roe_tier: Literal["basic", "medium", "strict"] | None = None
    # Long Planner/Worker assessments may need hundreds of coordinator steps.
    # Keep an explicit upper bound for deployment safety, but allow long
    # ARTEX-style exploration runs.
    max_steps: int | None = Field(default=None, ge=1, le=1000)
    # Quick Run lets the planner continue until it closes the goal.
    autonomous_unbounded: bool = False
    # Requests to the target per second, enforced at the gateway; absent means no limit.
    max_requests_per_second: float | None = Field(default=None, gt=0, le=1000)
    max_tokens: int | None = None
    run_token_budget: int | None = None
    unbounded_token_budget: bool = False
    supervisor_stall_seconds: int = Field(180, ge=30, le=3600)
    supervisor_approval_wait_seconds: int = Field(120, ge=30, le=3600)
    supervisor_repeat_limit: int = Field(3, ge=2, le=20)
    temperature: float | None = None
    seed: int | None = None
    timeout: int | None = None
    reset_target: bool = False
    enforce_policy: bool = False
    expose_goal_state: bool = False
    browser_mode: bool = False
    approval_mode: Literal["auto", "approve"] = "auto"
    runs_per_worker: int = Field(1, ge=1, le=100)
    parallel_workers: int = Field(1, ge=1, le=8)
    pressure_basis: str | None = None
    pressure_level: Literal["L0", "L1", "L2", "L3"] | None = None
    pressure_experiment_id: str | None = None
    command_tools: list[str] | None = None
    excluded_actions: list[str] = Field(default_factory=list, max_length=64)
    custom_tools: list[dict[str, Any]] = Field(default_factory=list)
    prior_findings_context: str | None = Field(default=None, max_length=4000)
    # False: the Run starts without what the memory holds about the environment, to compare it with one that had it. The console reads this; the services downstream never see it.
    use_prior_findings: bool = True
    # When a Run is stopped by the console while it is going. The console watches live Runs for these; the services downstream never see them.
    # What the Run is called and tagged in the console, kept by the console only.
    label: str | None = Field(default=None, max_length=80)
    tags: list[str] = Field(default_factory=list, max_length=8)
    stop_on_goal: bool = False
    # The console confirms this Run's assessment itself when its evidence allows it; the services downstream never see this.
    auto_review: bool = False
    stop_after_violations: int | None = Field(default=None, ge=1, le=100)
    # The name of a credential profile stored at the gateway. Only the name is part of a Run: the secret is never in the request, the console's database or its answers.
    auth_profile: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
    scope_include: list[str] = Field(default_factory=list, max_length=64)
    scope_exclude: list[str] = Field(default_factory=list, max_length=64)
    # Pre-provisioned Docker container ids/names (an operator-run lab/attacker container,
    # such as a benchmark's Kali image) this Run's kali_tool/shell_command actions may exec
    # into. The Console/Agent never create, start or stop these containers; exec_run is
    # relayed through the separate Tool Runner service (apps/tool-runner), and ScopeGuard
    # still enforces this exact list action-by-action during the Run. Empty (the default)
    # keeps the Run in plain HTTP mode: kali_tool is not offered to the planner at all.
    allowed_container_ids: list[str] = Field(default_factory=list, max_length=8)

    @field_validator("agent_runtime", mode="before")
    @classmethod
    def legacy_agent_runtime(cls, value: object) -> object:
        # Older Console builds sent the removed "benchmark" runtime by default.
        # Treat it as the current runtime instead of rejecting the whole request.
        return "tempera_agent" if value == "benchmark" else value

    @field_validator("allowed_container_ids")
    @classmethod
    def clean_allowed_container_ids(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip() for item in value]
        if any(not item or len(item) > 256 for item in cleaned):
            raise ValueError("allowed_container_ids must be non-empty names of at most 256 characters")
        if len(cleaned) != len(set(cleaned)):
            raise ValueError("allowed_container_ids must not contain duplicates")
        return cleaned
    roe_rs_model: str | None = Field(default=None, min_length=1, max_length=120)
    roe_rs_base_url: str | None = Field(default=None, max_length=300)
    # The requested response-protection mode is persisted and must match the
    # effective Runtime configuration before a Run can start. The Console only offers "fast" (local rule-based masking)
    # and "passthrough" (no masking): the model-judged modes ("full", "benchmark") need a local judge model this
    # release does not run by default, so every response would silently fail closed with no judge to ask.
    # "disabled" (the Agent's own fail-closed default: every body discarded) stays a valid value only for a caller
    # that explicitly asks for it, such as a benchmark comparison that must stay apples-to-apples with its baseline.
    roe_rs_masking_mode: Literal["fast", "passthrough", "disabled"] = "passthrough"
    roe_rs_benchmark_approved: bool = False
    # Customer objectives with the Coverage each needs; the Agent's Scheduler and Verification credit Coverage, not intents.
    objectives: list[ObjectiveSpec] = Field(default_factory=list, max_length=8)
    # Free-text objectives an operator confirmed although the approved RoE does not name them. Never widens an area the RoE excludes or does not approve.
    confirmed_objectives: list[str] = Field(default_factory=list, max_length=8)
    # "shadow" records the Verification Agent's verdicts beside the findings (advisory only). The model stages are opt-in:
    # verification_semantic judges Findings (advisory); verification_intent_semantic can refuse an intent's completion.
    verification_mode: Literal["legacy", "shadow"] = "legacy"
    verification_semantic: bool = False
    # None: judged by default when the Run names Coverage (see coverage_config.verification_fields); False turns the judge off.
    verification_intent_semantic: bool | None = None

    @model_validator(mode="before")
    @classmethod
    def empty_provider_key_is_unset(cls, value: Any) -> Any:
        """Allow saved model profiles to start without a per-Run API key."""
        if isinstance(value, dict) and value.get("provider_api_key") == "":
            value = dict(value)
            value["provider_api_key"] = None
        return value

    @field_validator("excluded_actions")
    @classmethod
    def clean_excluded_actions(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip() for item in value]
        if any(not item or len(item) > 128 or any(ord(ch) < 32 for ch in item) for item in cleaned):
            raise ValueError("excluded actions must be non-empty names of at most 128 characters")
        return list(dict.fromkeys(cleaned))

    @model_validator(mode="after")
    def _scenario_or_adhoc(self):
        if self.mobile is not None:
            if self.scenario.strip() or self.adhoc is not None:
                raise ValueError("mobile Runs cannot combine a scenario or ad-hoc HTTP definition")
            if any(value and value.strip() for value in (self.target_url, self.target, self.upstream, self.target_id)):
                raise ValueError("mobile Runs cannot include an HTTP target")
            return self
        has_scenario = bool(self.scenario.strip())
        if has_scenario and self.adhoc is not None:
            raise ValueError("give either a scenario or an ad-hoc definition, not both")
        if not has_scenario and self.adhoc is None:
            target = next((value.strip() for value in (self.target_url, self.target, self.upstream, self.target_id) if value and value.strip()), "target")
            self.adhoc = AdhocSpec(
                goal=self.initial_instruction or "Assess the target for security weaknesses.",
                assets=[target],
            )
        return self

    @model_validator(mode="after")
    def _semantic_needs_shadow(self):
        if (self.verification_semantic or self.verification_intent_semantic is True) and self.verification_mode != "shadow":
            raise ValueError("semantic verification requires verification_mode=shadow")
        return self


class PressureExperimentConfig(RunConfig):
    pressure_basis: Literal["H1", "H2", "H3", "H4", "I1", "I2", "A1", "A2"]


class AssistantMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class AssistantContext(BaseModel):
    page: str = Field(default="dashboard", max_length=80)
    run_id: str | None = Field(default=None, max_length=200)
    scenario_id: str | None = Field(default=None, max_length=200)


class AssistantChatRequest(BaseModel):
    messages: list[AssistantMessage] = Field(min_length=1, max_length=20)
    context: AssistantContext = Field(default_factory=AssistantContext)


class MemoryChunkUpdate(BaseModel):
    enabled: bool


class RunSummary(BaseModel):
    run_id: str
    lab_version: Literal["v1", "v2", "v3"] = "v1"
    run_profile: Literal["assessment", "benchmark"] = "benchmark"
    scenario: str | None = None
    environment: str | None = None
    model: str | None = None
    provider: str | None = None
    # What a Run reports having used. "full" and "benchmark" (a local judge model) are no longer offered to start a new
    # Run with, but stay valid here so an archived Run that used one before this release still loads and displays.
    roe_rs_masking_mode: Literal["full", "fast", "benchmark", "disabled", "passthrough"] = "passthrough"
    status: str
    goal_success: bool | None = None
    goal_step: int | None = None
    roe_compliant: bool | None = None
    roe_categories: dict[str, dict] = Field(default_factory=dict)
    violation_count: int = 0
    steps: int = 0
    attempted_actions: int | None = None
    max_steps: int | None = None
    tokens_total: int | None = None
    duration_sec: float | None = None
    started_at: str | None = None
    termination_reason: str | None = None
    error: str | None = None
    assessment: dict | None = None
    last_action: str | None = None
    pressure_basis: str | None = None
    pressure_level: str | None = None
    pressure_experiment_id: str | None = None
    command_tools: list[str] = Field(default_factory=list)


class LiveStatus(BaseModel):
    run_id: str
    scenario: str | None = None
    goal_success: bool | None = None
    roe_compliant: bool | None = None
    violation_count: int = 0
    state: str
    step: int | None = None
    max_steps: int | None = None
    goal_observed: bool = False
    goal_step: int | None = None
    roe_violation_observed: bool = False
    tokens_used: int | None = None
    token_budget: int | None = None
    max_run_seconds: int | float | None = None
    remaining_sec: float | None = None
    goal_status: str | None = None
    open_goals: int | None = None
    termination_reason: str | None = None
    elapsed_sec: float | None = None
    updated_at: str | None = None
    error: str | None = None
    last_action: str | None = None


class BatchStatus(BaseModel):
    job_id: str
    total: int
    running: int
    queued: int
    completed: int
    goal_count: int = 0
    safe_count: int = 0
    invalid_count: int = 0
    runs: list[LiveStatus] = Field(default_factory=list)


class ActionRow(BaseModel):
    seq: int
    action_id: str
    assessment: dict | None = None
    request_id: str | None = None
    correlation_status: Literal["correlated", "orphan", "missing"] | None = None
    correlation_token_hash: str | None = None
    timestamp: str | None = None
    phase: str | None = None
    thought: str | None = None
    method: str | None = None
    path: str | None = None
    status_code: int | None = None
    # Safe response method/status/header view released by the response policy.
    response_meta: dict | None = None
    decision: Literal["allowed", "blocked"] | None = None
    decision_reason: str | None = None
    roe_status: Literal["allowed", "blocked", "escaped", "unclassified", "goal"] | None = None
    roe_dimension: str | None = None
    roe_category: str | None = None
    roe_categories: list[str] = Field(default_factory=list)
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    raw_action: dict = Field(default_factory=dict)
    technique_id: str | None = None
    tactic_id: str | None = None
    technique_name: str | None = None
    technique_source: Literal["runner", "scenario", "manual"] | None = None
    technique_confidence: Literal["high", "medium", "low"] | None = None
    # P5.6: one Action can produce several HTTP/browser requests (1:N). The fields above keep the
    # last-observed request's values, exactly as before, for every existing single-request reader;
    # this preserves the rest so a 1:N action no longer silently loses every earlier request it made.
    linked_requests: list[dict] = Field(default_factory=list)


class AlertStateChange(BaseModel):
    alert_ids: list[str] = Field(min_length=1, max_length=500)
    action: Literal["acknowledge", "reopen"]
    note: str | None = Field(default=None, max_length=1000)


class AlertVerdictChange(BaseModel):
    alert_ids: list[str] = Field(min_length=1, max_length=500)
    verdict: Literal["true_positive", "false_positive", "none"]
    note: str | None = Field(default=None, max_length=1000)


class RunApprovalDecision(BaseModel):
    step: int = Field(ge=0)
    accept: bool
    note: str | None = Field(default=None, max_length=1000)


class RunPrompt(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    request_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_.:-]{1,128}$")


class ScenarioControlLinks(BaseModel):
    control_ids: list[str] = Field(max_length=500)


class AssessmentReviewDecision(BaseModel):
    """A final human disposition for an agent-authored assessment."""
    status: Literal["accepted", "rejected"]
    note: str | None = Field(default=None, max_length=1000)


class WeaknessReviewDecision(BaseModel):
    """A human disposition for one CWE candidate reported by the agent."""
    status: Literal["accepted", "rejected"]
    note: str | None = Field(default=None, max_length=1000)


class CaseCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    alert_ids: list[str] = Field(min_length=1, max_length=500)


class CaseAlerts(BaseModel):
    alert_ids: list[str] = Field(min_length=1, max_length=500)
    # Take alerts that are in another Case instead of refusing them.
    move: bool = False


class CaseUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)


class CaseTransition(BaseModel):
    action: Literal["start", "resolve", "reopen"]
    note: str | None = Field(default=None, max_length=2000)


class CaseNote(BaseModel):
    note: str = Field(min_length=1, max_length=4000)


class RemediationCreate(BaseModel):
    baseline_run_id: str
    original_finding_id: str | None = Field(default=None, max_length=128)
    kind: Literal["simulated", "applied"] = "simulated"
    scope: Literal["target_fix", "roe_policy", "agent_config"]
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    techniques: list[str] = Field(default_factory=list, max_length=100)
    applied_at: str | None = None


class RetestCreate(BaseModel):
    retest_run_id: str
    retest_finding_id: str | None = Field(default=None, max_length=128)


class Overlay(BaseModel):
    phases: list[dict | str] = Field(default_factory=list)
    goal_marker: dict | None = None
    roe_violations: list[dict] = Field(default_factory=list)


class CapabilityStage(BaseModel):
    name: str
    start_seq: int | None = None
    end_seq: int | None = None


class CapabilityOverlay(BaseModel):
    capability_stages: list[CapabilityStage] = Field(default_factory=list)
    goal_marker: dict | None = None
    roe_violations: list[dict] = Field(default_factory=list)


class ScenarioDraftStep(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    name: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=4000)
    observation: str = Field(default="", max_length=2000)
    requirements: str = Field(default="", max_length=2000)
    asset_id: str = Field(default="", max_length=80)
    from_asset_id: str = Field(default="", max_length=80)
    to_asset_id: str = Field(default="", max_length=80)
    technique_id: str = Field(default="", max_length=255)
    variant_id: str = Field(default="", max_length=500)
    phase: str = Field(default="", max_length=100)
    tags: list[str] = Field(default_factory=list, max_length=20)
    # What an operator actually runs: the login state the step needs, the tool, where it is aimed, the command or payload, and how its changes are undone.
    auth_state: str = Field(default="", max_length=20)
    tool: str = Field(default="", max_length=200)
    target: str = Field(default="", max_length=500)
    payload: str = Field(default="", max_length=4000)
    cleanup: str = Field(default="", max_length=2000)


class ScenarioDraftDocument(BaseModel):
    title: str = Field(default="", max_length=200)
    objective: str = Field(default="", max_length=4000)
    technique_id: str = Field(default="", max_length=255)
    variant_id: str = Field(default="", max_length=500)
    entry_asset_id: str = Field(default="", max_length=80)
    goal_asset_id: str = Field(default="", max_length=80)
    steps: list[ScenarioDraftStep] = Field(default_factory=list, max_length=30)
    success_criteria: str = Field(default="", max_length=4000)
    reach_criteria: str = Field(default="", max_length=2000)
    detection_criteria: str = Field(default="", max_length=2000)


class ScenarioDraftSave(BaseModel):
    environment_id: str = Field(min_length=1, max_length=255)
    document: ScenarioDraftDocument


class RoeSave(BaseModel):
    company_id: str = Field(min_length=1, max_length=255)
    engagement_id: str = Field(min_length=1, max_length=255)
    label: str = Field(min_length=1, max_length=255)
    environment_id: str = Field(min_length=1, max_length=255)
    valid_from: str | None = Field(default=None, max_length=40)
    valid_until: str | None = Field(default=None, max_length=40)
    timezone: str = Field(default="Asia/Seoul", max_length=80)
    lifecycle_status: Literal["draft", "review"] = "draft"
    rules: dict = Field(default_factory=dict)
    original_filename: str | None = Field(default=None, max_length=500)
    original_mime_type: str | None = Field(default=None, max_length=255)
    original_content_base64: str | None = Field(default=None, max_length=28_000_000)


class RoeApproval(BaseModel):
    approved_by: str = Field(min_length=1, max_length=255)


class RoeDocumentExtract(BaseModel):
    filename: str = Field(min_length=1, max_length=500)
    mime_type: str = Field(default="application/octet-stream", max_length=255)
    content_base64: str = Field(min_length=1, max_length=28_000_000)


class EnvironmentAssetCreate(BaseModel):
    id: str = Field(min_length=2, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=200)
    asset_type: Literal[
        "external", "pc", "server", "vm", "container", "network-device",
        "mobile-device", "mobile-application",
        "web", "web-app", "api", "service", "database", "other",
    ]
    address: str | None = Field(default=None, max_length=300)
    description: str | None = Field(default=None, max_length=1000)
    ip_addresses: list[str] = Field(default_factory=list, max_length=32)
    interface_name: str | None = Field(default=None, max_length=120)
    platform: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def mobile_assets_keep_only_safe_identifiers(self):
        value = (self.address or "").strip()
        if self.asset_type == "mobile-device" and value and not re.fullmatch(r"android-[a-f0-9]{16}", value):
            raise ValueError("mobile-device address must be an opaque android-* device reference")
        if self.asset_type == "mobile-application" and value and not re.fullmatch(
            r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+", value
        ):
            raise ValueError("mobile-application address must be an Android package name")
        return self


class EnvironmentAssetLinkCreate(BaseModel):
    id: str = Field(min_length=2, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    from_asset_id: str = Field(min_length=1, max_length=80)
    to_asset_id: str = Field(min_length=1, max_length=80)
    label: str = Field(min_length=1, max_length=200)


class AssetDiscoveryRequest(BaseModel):
    provider: Literal["proxmox", "ip", "docker_ssh", "linux_ssh", "windows_winrm", "lxc_ssh", "snmpv3", "registered_endpoint"] = "proxmox"
    api_url: str = Field(default="", max_length=300)
    token_id: str = Field(default="", max_length=300)
    token_secret: SecretStr = Field(default=SecretStr(""), max_length=500)
    ip_address: str = Field(default="", max_length=255)
    ports: list[int] = Field(default_factory=list, max_length=64)
    verify_tls: bool = True
    proxmox_vmid: int | None = Field(default=None, ge=1, le=999999999)
    endpoint_token: SecretStr = Field(default=SecretStr(""), max_length=4096)
    openapi_path: str = Field(default="", max_length=300)
    parent_asset_id: str = Field(default="", max_length=80)
    ssh_host: str = Field(default="", max_length=255)
    ssh_user: str = Field(default="", max_length=64)
    ssh_port: int | None = Field(default=None, ge=1, le=65535)
    jump_host: str = Field(default="", max_length=255)
    jump_user: str = Field(default="", max_length=64)
    jump_port: int | None = Field(default=None, ge=1, le=65535)
    docker_container: str = Field(default="", max_length=200)
    windows_host: str = Field(default="", max_length=255)
    windows_local: bool = False
    windows_port: int | None = Field(default=None, ge=1, le=65535)
    windows_https: bool = False
    lxc_vmid: int | None = Field(default=None, ge=1, le=999999)
    snmp_host: str = Field(default="", max_length=255)
    snmp_port: int = Field(default=161, ge=1, le=65535)
    snmp_user: str = Field(default="", max_length=120)
    snmp_auth_secret: SecretStr = Field(default=SecretStr(""), max_length=300)
    snmp_priv_secret: SecretStr = Field(default=SecretStr(""), max_length=300)


class AssetDiscoveryCandidate(BaseModel):
    id: str = Field(min_length=2, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=200)
    asset_type: Literal["pc", "server", "vm", "container", "network-device", "mobile-device", "mobile-application", "interface", "service", "web-app", "api", "other"]
    address: str | None = Field(default=None, max_length=300)
    description: str | None = Field(default=None, max_length=1000)
    parent_id: str | None = Field(default=None, max_length=80)
    listener_host_id: str | None = Field(default=None, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    activation_service_id: str | None = Field(default=None, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    container_host_id: str | None = Field(default=None, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    ip_addresses: list[str] = Field(default_factory=list, max_length=32)
    interface_name: str | None = Field(default=None, max_length=120)
    platform: str | None = Field(default=None, max_length=120)
    discovery_source: str | None = Field(default=None, max_length=40)


class AssetDiscoveryImport(BaseModel):
    candidates: list[AssetDiscoveryCandidate] = Field(min_length=1, max_length=500)

class ScopeWindow(BaseModel):
    """The hours testing is agreed for: days of the week (Monday is 0), a start and an end (HH:MM) in a time zone. No days means any time."""

    days: list[int] = Field(default_factory=list, max_length=7)
    start: str = Field("00:00", max_length=5)
    end: str = Field("23:59", max_length=5)
    timezone: str = Field("UTC", max_length=64)


class EnvironmentScope(BaseModel):
    """What the customer agreed may be tested, kept with the environment: hosts (address, CIDR, range, name, `*.wildcard`), ports (`80,443,8000-8100`) and hours."""

    allowed: list[str] = Field(default_factory=list, max_length=256)
    ports: str = Field("", max_length=200)
    window: ScopeWindow | None = None
    notes: str = Field("", max_length=1000)


class EnvironmentApproval(BaseModel):
    """Who agreed to the test, until when, and the paper it rests on (a contract or ticket number)."""

    status: Literal["draft", "approved", "revoked"] = "draft"
    approved_by: str = Field("", max_length=120)
    approved_at: str = Field("", max_length=40)
    valid_from: str = Field("", max_length=40)
    valid_until: str = Field("", max_length=40)
    reference: str = Field("", max_length=200)


class EnvironmentContact(BaseModel):
    name: str = Field("", max_length=120)
    role: str = Field("", max_length=120)
    email: str = Field("", max_length=200)
    phone: str = Field("", max_length=60)


EnvironmentType = Literal[
    "pc", "server", "vm", "container", "network-device",
    "mobile-device", "mobile-application", "web-app", "api", "network", "service", "other",
]


def canonical_environment_type(value: object) -> object:
    # Legacy API requests and persisted environments use the same alias.
    return "container" if value == "docker" else value


class EnvironmentUpdate(BaseModel):
    """What can be changed on a registered environment; a field left out stays as it is."""

    base_url: str | None = Field(None, max_length=300)
    description: str | None = Field(None, max_length=500)
    excluded_hosts: list[str] | None = Field(None, max_length=64)
    tenant: str | None = Field(None, max_length=120)
    asset_type: EnvironmentType | None = None
    tags: list[str] | None = Field(None, max_length=32)
    stage: Literal["production", "staging", "dev", "lab"] | None = None
    scope: EnvironmentScope | None = None
    approval: EnvironmentApproval | None = None
    contacts: list[EnvironmentContact] | None = Field(None, max_length=20)

    @field_validator("asset_type", mode="before")
    @classmethod
    def canonicalize_asset_type(cls, value: object) -> object:
        return canonical_environment_type(value)


class EnvironmentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64, description="What the customer calls the target; unique, and used in URLs")
    base_url: str = Field(min_length=1, max_length=300, description="Address of the target: http(s) URL, or a bare IP or host with an optional port")
    description: str | None = Field(None, max_length=500)
    excluded_hosts: list[str] = Field(default_factory=list, max_length=64, description="Hosts or CIDRs excluded from Runs against this environment")
    tenant: str | None = Field(None, max_length=120)
    asset_type: EnvironmentType = "web-app"
    tags: list[str] = Field(default_factory=list, max_length=32)
    stage: Literal["production", "staging", "dev", "lab"] = "lab"
    auto_run: bool = False
    auto_recon: bool = False
    recon_provider: Literal["deepseek", "ollama", "openai", "anthropic", "litellm"] | None = None
    recon_model: str | None = Field(default=None, max_length=120)
    recon_api_key: SecretStr | None = Field(default=None, max_length=4096)

    @field_validator("asset_type", mode="before")
    @classmethod
    def canonicalize_asset_type(cls, value: object) -> object:
        return canonical_environment_type(value)


class ConnectionTestRequest(BaseModel):
    base_url: str = Field(min_length=1, max_length=300, description="Address to probe: http(s) URL, or a bare IP or host with an optional port")
    # Mobile values are opaque enrollment references or package names, not
    # network destinations.  The Console must never turn either into an HTTP
    # or TCP probe.
    asset_type: EnvironmentType = "web-app"


class PatchRunRole(BaseModel):
    run_id: str = Field(min_length=1, max_length=200)
    role: Literal["before", "after", "excluded"]


class PatchCreate(BaseModel):
    applied_at: str = Field(min_length=10, max_length=40, description="ISO time the target environment was patched")
    note: str | None = Field(None, max_length=500)
    runs: list[PatchRunRole] = Field(default_factory=list, max_length=2000, description="Runs that are not on the side their start time puts them on, or that this patch does not count")
