"""Operator execution profile resolved for the ARTEX action boundary."""
from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit

from tempera.db.tasks import TaskStore
from tempera.scope.models import HttpScopeRule

_HTTP_SCOPE_FIELDS = frozenset({
    "destructive_actions", "allowed_hosts", "allowed_protocols", "allowed_ports",
    "http_rules", "allow_read_query_value_variants",
    "operator_include_urls", "operator_exclude_urls", "operator_forbidden",
    # Not an HTTP rule itself, but a Run's one `scope` dict carries both: a
    # kali_tool-enabled Run still has HTTP scope options parsed here, and
    # runtime/config.py's build_initial_state already treats this field as
    # legitimate (it is what ScopeGuard enforces kali_tool/shell_command
    # container_id against). Rejecting it here would fail any Run that
    # combines HTTP scope with container execution.
    "allowed_container_ids",
})

def resolve_execution_profile(config: dict) -> str:
    policy = config.get("policy", {})
    if not isinstance(policy, dict):
        raise TypeError("policy must be a mapping")
    profile = policy.get("execution_profile")
    if profile is not None:
        if profile not in ("autonomous", "roe", "read_only_first"):
            raise ValueError("policy.execution_profile must be autonomous, roe, or read_only_first")
        return profile
    scope = config.get("scope", {})
    if isinstance(scope, dict) and scope.get("destructive_actions") is False:
        return "read_only_first"
    return "autonomous"


def review_planner_response_enabled(config: dict) -> bool:
    policy = config.get("policy", {})
    if not isinstance(policy, dict):
        raise TypeError("policy must be a mapping")
    enabled = policy.get("review_planner_response", False)
    if type(enabled) is not bool:
        raise TypeError("policy.review_planner_response must be a boolean")
    return enabled


def goal_constraints(config: dict) -> tuple[tuple[str, str], ...]:
    """Normalize operator constraints into ARTEX allow/deny task rows."""
    goal = config.get("goal", {})
    if not isinstance(goal, dict):
        raise TypeError("goal must be a mapping")
    raw = goal.get("constraints", [])
    if not isinstance(raw, list):
        raise TypeError("goal.constraints must be a list")
    result = []
    for entry in raw:
        if isinstance(entry, str):
            kind, value = "deny", entry
        elif isinstance(entry, dict) and set(entry) == {"kind", "text"}:
            kind, value = entry["kind"], entry["text"]
        else:
            raise ValueError("goal.constraints entries must be text or kind/text mappings")
        if kind not in ("allow", "deny") or not isinstance(value, str) or not value.strip():
            raise ValueError("goal.constraints require allow/deny and nonempty text")
        result.append((kind, value.strip()))
    return tuple(result)


def goal_expected_http_status(config: dict, planner_mode: str) -> int | None:
    """Resolve a single, explicit HTTP observation goal."""
    goal = config.get("goal", {})
    if "expected_http_status" not in goal:
        return None
    status = goal["expected_http_status"]
    if type(status) is not int or not 100 <= status <= 599:
        raise ValueError("goal.expected_http_status must be an integer between 100 and 599")
    if planner_mode != "state_based" or goal.get("goals") or goal.get("template_id") is not None:
        raise ValueError("goal.expected_http_status requires a single state_based goal without a template")
    return status


def http_scope_options(config: dict) -> tuple[tuple[HttpScopeRule, ...], bool]:
    """Parse exact HTTP rules used by both planning and the action boundary."""
    scope = config.get("scope", {})
    if not isinstance(scope, dict):
        raise TypeError("scope must be a mapping")
    unknown = set(scope) - _HTTP_SCOPE_FIELDS
    if unknown:
        raise ValueError(f"unsupported HTTP scope fields: {sorted(unknown)}")
    if "destructive_actions" in scope and type(scope["destructive_actions"]) is not bool:
        raise TypeError("scope.destructive_actions must be boolean")
    raw = scope.get("http_rules", [])
    if not isinstance(raw, list):
        raise TypeError("scope.http_rules must be a list")
    rules = tuple(HttpScopeRule.from_dict(item) for item in raw)
    if len({rule.rule_id for rule in rules}) != len(rules):
        raise ValueError("scope.http_rules rule_id values must be distinct")
    for field in ("operator_include_urls", "operator_exclude_urls", "operator_forbidden"):
        entries = scope.get(field, [])
        if not isinstance(entries, list) or any(
            not isinstance(item, str) or not item.strip() for item in entries
        ):
            raise ValueError(f"scope.{field} must be a list of non-empty strings")
        if len(entries) != len(set(entries)):
            raise ValueError(f"scope.{field} must not contain duplicates")
        if field.endswith("_urls"):
            for item in entries:
                parsed = urlsplit(item)
                if (parsed.scheme not in ("http", "https") or not parsed.hostname
                        or parsed.username or parsed.password or parsed.query or parsed.fragment):
                    raise ValueError(f"scope.{field} entries must be HTTP URLs without query or fragment")
                _ = parsed.port  # Reject malformed ports before an action reaches ScopeGuard.
                path = parsed.path or "/"
                if ("%" in path or "\\" in path or "//" in path
                        or any(segment in (".", "..") for segment in path.split("/"))):
                    raise ValueError(f"scope.{field} contains an ambiguous URL path")
    variants = scope.get("allow_read_query_value_variants", False)
    if type(variants) is not bool:
        raise TypeError("scope.allow_read_query_value_variants must be boolean")
    return rules, variants


def resolve_task_goal(config: dict) -> tuple[str | None, str | None, int | None]:
    """Resolve a workspace template once; a resumed run can use its saved snapshot."""
    goal = config.get("goal")
    if not isinstance(goal, dict):
        raise TypeError("goal must be a mapping")
    template_id = goal.get("template_id")
    if template_id is None:
        return goal.get("description"), None, None
    if type(template_id) is not int or template_id < 1:
        raise ValueError("goal.template_id must be a positive integer")
    if "description" in goal:
        raise ValueError("goal.description and goal.template_id cannot be combined")
    snapshot = config.get("_template_snapshot")
    if snapshot is None:
        runtime = config.get("runtime", {})
        if not isinstance(runtime, dict):
            raise TypeError("runtime must be a mapping")
        database = Path(runtime.get("artifact_dir") or ".run_results") / "templates.sqlite3"
        if not database.is_file():
            raise ValueError(f"template workspace not found: {database}")
        snapshot = TaskStore(database, readonly=True).get_template(template_id)
    elif not isinstance(snapshot, dict) or snapshot.get("id") != template_id:
        raise ValueError("saved template snapshot does not match goal.template_id")
    return snapshot["goal"], snapshot["description"], template_id
