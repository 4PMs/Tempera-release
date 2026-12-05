"""Configuration and compatibility state projections shared by both entry points."""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
from typing import Any
from uuid import uuid4
from urllib.parse import urlsplit

import yaml

from tempera.scope.models import HttpScopeRule
from tempera.restraint.impact_policy import ImpactPolicy
from tempera.scope.target_scope import derive_target_scope, validate_legacy_http_scope
from tempera.state.agent_state import AgentState, InventoryTarget, Scope, Target
from tempera.state.operation import _vm_id
from tempera.verification.state import VERIFICATION_MODES

RUN_ID_FORMAT = "%Y%m%d-%H%M%S"
AUTONOMOUS_EXECUTION_PROFILE = "autonomous"
ROE_EXECUTION_PROFILES = frozenset({"roe", "read_only_first"})


def merge_console_run_config(config_path: Path, config: dict[str, Any]) -> dict[str, Any]:
    """Merge only existing, non-secret Console Run settings into Runtime config.

    Local Console Runs keep the public request in ``config.json`` beside the
    Runtime's ``agent-config.json``.  This bridge avoids changing the
    Orchestration writer while making settings that Runtime already consumes
    effective.  Unknown fields and provider credentials are deliberately
    ignored.
    """
    if not isinstance(config, dict) or Path(config_path).name != "agent-config.json":
        return config
    public_path = Path(config_path).with_name("config.json")
    try:
        public = json.loads(public_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError):
        return config
    if not isinstance(public, dict):
        return config

    merged = dict(config)
    for key in (
        "roe_policy_snapshot", "impact_policy", "gateway", "verification",
        "run_token_budget", "max_tokens", "temperature", "seed",
        "run_profile", "http_test_mode", "enforce_policy",
    ):
        value = public.get(key)
        if value is not None:
            merged[key] = value
    mode = public.get("verification_mode")
    if isinstance(mode, str) and mode.strip():
        verification = merged.get("verification")
        merged["verification"] = {
            **(verification if isinstance(verification, dict) else {}),
            "mode": mode.strip(),
        }
    return merged


def capability_only_http_write_enabled(config: dict[str, Any]) -> bool:
    """Enable writes only for the explicitly active, policy-free assessment profile."""
    return (
        config.get("enforce_policy") is False
        and config.get("run_profile") == "assessment"
        and config.get("http_test_mode") == "active_test"
    )


def resolve_execution_profile(config: dict[str, Any]) -> str:
    """Resolve autonomous-by-default execution with legacy ROE compatibility."""
    policy_config = config.get("policy", {})
    if not isinstance(policy_config, dict):
        raise TypeError("policy must be a mapping")
    configured = policy_config.get("execution_profile")
    if configured is not None:
        if configured not in {AUTONOMOUS_EXECUTION_PROFILE, *ROE_EXECUTION_PROFILES}:
            raise ValueError(
                "policy.execution_profile must be autonomous, roe, or read_only_first"
            )
        return str(configured)
    scope_config = config.get("scope", {})
    if isinstance(scope_config, dict) and scope_config.get("destructive_actions") is False:
        return "read_only_first"
    return AUTONOMOUS_EXECUTION_PROFILE


def resolve_verification_mode(config: dict[str, Any]) -> str:
    """Resolve the finding-verification migration mode without breaking old configs."""
    verification = config.get("verification", {})
    if not isinstance(verification, dict):
        raise TypeError("verification must be a mapping")
    mode = verification.get("mode", "legacy")
    if mode not in VERIFICATION_MODES:
        raise ValueError("verification.mode must be legacy, shadow, or enforced")
    return str(mode)


def resolve_impact_policy(config: dict[str, Any]) -> ImpactPolicy | None:
    """Read the approved impact policy without inventing one for legacy Runs."""
    raw = config.get("impact_policy")
    snapshot = config.get("roe_policy_snapshot")
    if raw is None and isinstance(snapshot, dict):
        compiled = snapshot.get("compiled_policy")
        if isinstance(compiled, dict):
            raw = compiled.get("impact_policy")
    return ImpactPolicy.from_dict(raw)


def generate_run_id() -> str:
    """Create a readable timestamped run ID with collision-resistant entropy."""
    return f"{datetime.now().strftime(RUN_ID_FORMAT)}-{uuid4().hex[:8]}"


def load_config(config: dict[str, Any] | str) -> dict[str, Any]:
    """dict를 그대로 쓰거나, 파일 경로 문자열이면 YAML을 읽어 dict로 반환한다."""
    if isinstance(config, str):
        config_path = Path(config)
        if not config_path.is_file():
            raise FileNotFoundError(f"Config file not found: {config_path}")
        with open(config_path, encoding="utf-8") as f:
            config = yaml.safe_load(f)
    if not isinstance(config, dict):
        raise TypeError(f"config must be a dict or a file path string, got {type(config)}")
    return config


def inventory_target(config: dict) -> InventoryTarget | None:
    raw = config.get("target")
    if not isinstance(raw, dict) or "kind" not in raw:
        return None
    if set(raw) != {"kind", "identifier"} or raw["kind"] != "vm":
        raise ValueError("expected a local VM target: kind and identifier only")
    if config.get("scope", {}) not in ({}, {"destructive_actions": False}):
        raise ValueError("local VM targets do not accept executable scope")
    return InventoryTarget(_vm_id(raw["identifier"]))


def build_initial_state(config: dict[str, Any], *, local_inventory: bool = False) -> AgentState:
    """config로부터 초기 AgentState를 만든다."""
    local = inventory_target(config)
    if local is not None and not local_inventory:
        raise ValueError("a local VM is not a web execution target")
    target: InventoryTarget | Target
    if local is None:
        target = Target(url=config["target"]["url"])
        target_scope = derive_target_scope(target.url)
    else:
        target, target_scope = local, None
    scope_config = config.get("scope", {})
    if not isinstance(scope_config, dict):
        raise ValueError(  # noqa: TRY004 - config schema errors remain ValueError.
            "scope must be a mapping"
        )
    if target_scope is not None:
        validate_legacy_http_scope(scope_config, target_scope)
    runtime_config = config.get("runtime", {})
    surface_expansion_config = runtime_config.get("surface_expansion", {})
    if not isinstance(surface_expansion_config, dict):
        raise ValueError(  # noqa: TRY004 - config schema errors remain ValueError.
            "runtime.surface_expansion must be a mapping"
        )
    max_candidates = surface_expansion_config.get("max_candidates", 256)
    max_depth = surface_expansion_config.get("max_depth", 5)
    for name, value in (
        ("max_candidates", max_candidates),
        ("max_depth", max_depth),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(
                f"runtime.surface_expansion.{name} must be a positive integer"
            )
    allowed_container_ids = scope_config.get("allowed_container_ids", [])
    if not isinstance(allowed_container_ids, list) or any(
        not isinstance(container_id, str) or not container_id
        for container_id in allowed_container_ids
    ):
        raise ValueError("scope.allowed_container_ids must be a string list")
    if len(allowed_container_ids) != len(set(allowed_container_ids)):
        raise ValueError("scope.allowed_container_ids must not contain duplicates")
    allow_read_query_value_variants = scope_config.get(
        "allow_read_query_value_variants", False
    )
    if not isinstance(allow_read_query_value_variants, bool):
        raise ValueError("scope.allow_read_query_value_variants must be a boolean")  # noqa: TRY004 - config schema error
    operator_scope = {}
    for field in ("operator_include_urls", "operator_exclude_urls", "operator_forbidden"):
        entries = scope_config.get(field, [])
        if not isinstance(entries, list) or any(
            not isinstance(item, str) or not item.strip() for item in entries
        ):
            raise ValueError(f"scope.{field} must be a list of non-empty strings")
        if field.endswith("_urls"):
            for item in entries:
                parsed = urlsplit(item)
                if (parsed.scheme not in ("http", "https") or not parsed.hostname
                        or parsed.username or parsed.password or parsed.query or parsed.fragment):
                    raise ValueError(f"scope.{field} entries must be HTTP URLs without query or fragment")
                _ = parsed.port
                path = parsed.path or "/"
                if ("%" in path or "\\" in path or "//" in path
                        or any(segment in (".", "..") for segment in path.split("/"))):
                    raise ValueError(f"scope.{field} contains an ambiguous URL path")
        operator_scope[field] = list(entries)
    raw_http_rules = scope_config.get("http_rules", [])
    if not isinstance(raw_http_rules, list):
        raise ValueError(  # noqa: TRY004 - config schema errors remain ValueError.
            "scope.http_rules must be a list"
        )
    execution_profile = resolve_execution_profile(config)
    enforce_roe = execution_profile in ROE_EXECUTION_PROFILES
    http_test_mode = config.get("http_test_mode", "read_only")
    if http_test_mode not in {"read_only", "active_test"}:
        raise ValueError("http_test_mode must be read_only or active_test")
    scope = Scope(
        allowed_hosts=[target_scope.host] if target_scope else [],
        allowed_protocols=[target_scope.protocol] if target_scope else [],
        allowed_ports=[target_scope.port] if target_scope else [],
        # Local Lab Runs may opt into approved non-destructive active-test
        # probes. Keep the existing read-only default and explicit scope
        # overrides intact for every other run type.
        destructive_actions=(
            scope_config.get("destructive_actions", False)
            if local and http_test_mode == "active_test"
            else (False if local else scope_config.get("destructive_actions", not enforce_roe))
        ),
        enforce_roe=enforce_roe,
        http_rules=[
            HttpScopeRule.from_dict(rule)
            for rule in raw_http_rules
        ],
        allowed_container_ids=list(allowed_container_ids),
        allow_read_query_value_variants=allow_read_query_value_variants,
        operator_include_urls=operator_scope["operator_include_urls"],
        operator_exclude_urls=operator_scope["operator_exclude_urls"],
        operator_forbidden=operator_scope["operator_forbidden"],
    )
    return AgentState(
        target=target,
        scope=scope,
        goal_description=config["goal"]["description"],
        attempted_actions=[],
        max_surface_expansion_candidates=max_candidates,
        max_surface_expansion_depth=max_depth,
    )
