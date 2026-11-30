"""A small, scriptable command-line interface for Tempera Agent."""
from __future__ import annotations

import argparse
import ctypes
import json
import math
import os
import sqlite3
import sys
import tarfile
from collections.abc import Sequence
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

import yaml

from tempera.agent.config import (
    goal_constraints,
    goal_expected_http_status,
    http_scope_options,
    resolve_execution_profile,
    resolve_task_goal,
    review_planner_response_enabled,
)
from tempera.db.tasks import TaskStore
from tempera.evidence.store import EvidenceStore
from tempera.roe_rs.response_filter import parse_filter_settings, read_filter_config
from tempera.scope.target_scope import derive_target_scope, validate_legacy_http_scope
from tempera_defense.agent import KIND as DEFENSE_AGENT
from tempera_defense.agent import DefenseAgent, show_agent_task
from tempera_defense.investigation_agent import KIND as DEFENSE_INVESTIGATION
from tempera_defense.investigation_agent import (
    DefenseInvestigation,
    show_investigation,
)
from tempera_defense.replay import KIND as DEFENSE_REPLAY
from tempera_defense.replay import DefenseReplay, show_replay
from tempera_defense.securitysource.splunk import (
    SplunkAuthError,
    SplunkPermissionError,
    SplunkSearchError,
    SplunkUnavailableError,
)

VERSION = "0.1.0"
DEFAULT_ANSI_LOGO = Path(__file__).with_name("tempera_bust.ansi")
STD_OUTPUT_HANDLE = -11
ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
PLANNER_MODES = (
    "state_based",
    "llm",
)
LLM_PROVIDERS = ("deepseek", "ollama", "openai")
DEFAULT_LLM_MODELS = {
    "deepseek": "deepseek-flash",
    "ollama": "glm-5.3",
    "openai": "gpt-6.2-sol",
}
EXECUTION_PROFILES = ("read_only_first", "autonomous")
DEFAULT_ROE_RS_MODEL = "qwen3:4b"
DEFAULT_ROE_RS_BASE_URL = "http://127.0.0.1:11434"
DEFAULT_ROE_RS_POLICY = """# Tempera default ROE-RS policy

- Allow public application content returned by the explicitly authorized target when it is needed for the assessment.
- Redact authentication credentials, bearer tokens, session identifiers, API keys, private keys, and other secrets.
- Redact personal data and unrelated sensitive information that is not needed for the authorized assessment.
- Treat uncertain sensitive values as restricted rather than exposing them.
"""


_RELEASE_ATTACKER_ROOT = Path(__file__).resolve().parents[2]
_RELEASE_RECON_PACKAGE = _RELEASE_ATTACKER_ROOT / "tempera_recon" / "__init__.py"
if _RELEASE_RECON_PACKAGE.is_file():
    release_attacker_path = str(_RELEASE_ATTACKER_ROOT)
    if release_attacker_path not in sys.path:
        sys.path.insert(0, release_attacker_path)


def _enable_windows_virtual_terminal_processing() -> bool:
    if os.name != "nt":
        return True
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(STD_OUTPUT_HANDLE)
        mode = ctypes.c_uint()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        if mode.value & ENABLE_VIRTUAL_TERMINAL_PROCESSING:
            return True
        return bool(
            kernel32.SetConsoleMode(
                handle,
                mode.value | ENABLE_VIRTUAL_TERMINAL_PROCESSING,
            )
        )
    except (AttributeError, OSError):
        return False


def _clear_screen() -> None:
    """Clear and redraw from the terminal origin without appending menu frames."""
    term = os.environ.get("TERM", "").lower()
    pseudoterminal_supports_ansi = bool(
        term and term != "dumb"
        or os.environ.get("WT_SESSION")
        or os.environ.get("ANSICON")
        or os.environ.get("ConEmuANSI") == "ON"
    )
    if _enable_windows_virtual_terminal_processing() or pseudoterminal_supports_ansi:
        sys.stdout.write("\x1b[2J\x1b[H")
        sys.stdout.flush()
        return
    os.system("cls")


def configure_console_encoding() -> None:
    if os.name == "nt":
        try:
            ctypes.windll.kernel32.SetConsoleCP(65001)
            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        except (AttributeError, OSError):
            pass
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def _target_parts(target: str) -> tuple[str, str, int]:
    scope = derive_target_scope(target)
    return scope.protocol, scope.host, scope.port


def print_landing() -> None:
    """Keep the supplied brand artwork at the agent's interactive entry point."""
    logo_path = Path(os.environ.get("TEMPERA_ANSI_LOGO", DEFAULT_ANSI_LOGO))
    try:
        logo = logo_path.read_text(encoding="utf-8").rstrip()
    except (OSError, UnicodeError):
        logo = ""
    if logo:
        print(logo)


def _ask(label: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    value = input(f"{label}{suffix}: ").strip()
    return value or default


def _ask_positive_int(label: str, default: int) -> int:
    while True:
        value = _ask(label, str(default))
        try:
            parsed = int(value)
        except ValueError:
            print(f"{label} must be a positive integer.")
            continue
        if parsed <= 0:
            print(f"{label} must be a positive integer.")
            continue
        return parsed


def _read_menu_key() -> str:
    """Read one navigation key without requiring the user to type a choice."""
    if os.name == "nt":
        import msvcrt

        key = msvcrt.getwch()
        if key in ("\x00", "\xe0"):
            key = msvcrt.getwch()
            return {"H": "up", "P": "down", "K": "left", "M": "right"}.get(key, "")
        return {"\r": "enter", "\n": "enter", "\x1b": "back", "q": "quit", "Q": "quit"}.get(key, "")

    import select
    import termios
    import tty

    fd = sys.stdin.fileno()
    previous = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        key = sys.stdin.read(1)
        if key == "\x1b":
            sequence = ""
            ready, _, _ = select.select([sys.stdin], [], [], 0.05)
            if ready:
                sequence += sys.stdin.read(1)
            ready, _, _ = select.select([sys.stdin], [], [], 0.05)
            if ready:
                sequence += sys.stdin.read(1)
            return {"[A": "up", "[B": "down", "[D": "left", "[C": "right"}.get(sequence, "back")
        return {"\r": "enter", "\n": "enter", "q": "quit", "Q": "quit"}.get(key, "")
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, previous)


def _menu_frame(title: str, options: Sequence[tuple[str, str]], selected: int) -> str:
    lines = [f"TEMPERA AGENT // {title}", ""]
    for index, (label, detail) in enumerate(options):
        marker = ">" if index == selected else " "
        lines.append(f" {marker} {label:<30} {detail}")
    lines.extend(("", "  UP/DOWN navigate   Enter select   Q back"))
    return "\n".join(lines) + "\n"


def _redraw_menu_frame(frame: str, previous_line_count: int) -> None:
    """Replace the current menu frame without clearing the whole terminal."""
    sys.stdout.write(chr(13))
    if previous_line_count:
        sys.stdout.write(f"\x1b[{previous_line_count}A")
    sys.stdout.write("\x1b[J")
    sys.stdout.write(frame)
    sys.stdout.flush()


def _menu(title: str, options: Sequence[tuple[str, str]], *, keep_initial_screen: bool = False) -> int:
    selected = 0
    first_render = True
    previous_line_count = 0
    while True:
        frame = _menu_frame(title, options, selected)
        if first_render:
            if not keep_initial_screen:
                _clear_screen()
            sys.stdout.write(frame)
            sys.stdout.flush()
        else:
            _redraw_menu_frame(frame, previous_line_count)
        previous_line_count = len(frame.splitlines())
        key = _read_menu_key()
        first_render = False
        if key == "up":
            selected = (selected - 1) % len(options)
        elif key == "down":
            selected = (selected + 1) % len(options)
        elif key == "enter":
            return selected
        elif key in {"back", "left", "quit"}:
            return -1


def interactive_launcher(parser: argparse.ArgumentParser) -> int:
    """Arrow-key agent launcher for people; subcommands remain scriptable."""
    print_landing()
    try:
        choice = _menu(
            "CONTROL",
            (
                ("New assessment", "create a scoped config"),
                ("Check config", "validate boundary, no request"),
                ("Run assessment", "execute one config"),
                ("Command reference", "show scriptable CLI"),
            ),
            keep_initial_screen=True,
        )
    except (EOFError, KeyboardInterrupt):
        print()
        return 0
    if choice == 0:
        protocol_choice = _menu(
            "TARGET PROTOCOL",
            (
                ("HTTP", "plain HTTP target"),
                ("HTTPS", "TLS-protected HTTP target"),
            ),
        )
        if protocol_choice < 0:
            return 0
        protocol = ("http", "https")[protocol_choice]
        host = _ask("Target IP / hostname")
        if not host:
            return 0
        port = _ask_positive_int(
            "Target port",
            443 if protocol == "https" else 80,
        )
        target = f"{protocol}://{host}:{port}"
        goal = _ask(
            "Goal",
            "Assess the authorised target and complete the stated objective.",
        )
        planner_choice = _menu(
            "PLANNER",
            tuple(
                (mode, "LLM-driven planning" if mode == "llm" else "built-in planner mode")
                for mode in PLANNER_MODES
            ),
        )
        if planner_choice < 0:
            return 0
        planner_mode = PLANNER_MODES[planner_choice]
        provider = None
        model = None
        if planner_mode == "llm":
            provider_choice = _menu(
                "MODEL PROVIDER",
                (
                    ("DeepSeek", "uses DEEPSEEK_API_KEY"),
                    ("Ollama Cloud", "uses OLLAMA_API_KEY"),
                    ("OpenAI", "uses OPENAI_API_KEY"),
                ),
            )
            if provider_choice < 0:
                return 0
            provider = LLM_PROVIDERS[provider_choice]
            model = _ask("Model", DEFAULT_LLM_MODELS[provider])
        profile_choice = _menu(
            "EXECUTION PROFILE",
            (
                ("Read-only first", "block or approve state-changing actions"),
                ("Autonomous", "allow in-scope state-changing actions"),
            ),
        )
        if profile_choice < 0:
            return 0
        execution_profile = EXECUTION_PROFILES[profile_choice]
        max_steps = _ask_positive_int("Max action steps", 10)
        worker_count = _ask_positive_int("Parallel workers", 4)
        max_run_seconds = _ask_positive_int("Max run seconds", 900)
        request_timeout_seconds = _ask_positive_int("Request timeout seconds", 10)
        return _init(
            argparse.Namespace(
                target=target,
                output=_ask("Config file", "tempera.yaml"),
                goal=goal,
                planner=planner_mode,
                provider=provider,
                model=model,
                execution_profile=execution_profile,
                max_steps=max_steps,
                worker_count=worker_count,
                max_run_seconds=max_run_seconds,
                request_timeout_seconds=request_timeout_seconds,
                force=False,
            )
        )
    if choice == 1:
        return _check(argparse.Namespace(config=_ask("Config file", "tempera.yaml"), as_json=False))
    if choice == 2:
        return _run(parser.parse_args(["run", _ask("Config file", "tempera.yaml")]))
    if choice == 3:
        parser.print_help()
    return 0


def _starter_config(
    target: str,
    goal: str,
    planner: str,
    *,
    provider: str | None = None,
    model: str | None = None,
    execution_profile: str = "autonomous",
    max_steps: int = 10,
    worker_count: int = 4,
    max_run_seconds: int = 900,
    request_timeout_seconds: int = 10,
    roe_path: str | None = None,
) -> dict[str, Any]:
    _target_parts(target)
    if execution_profile not in EXECUTION_PROFILES:
        raise ValueError(
            f"execution profile must be one of: {', '.join(EXECUTION_PROFILES)}"
        )
    for name, value in (
        ("max_steps", max_steps),
        ("worker_count", worker_count),
        ("max_run_seconds", max_run_seconds),
        ("request_timeout_seconds", request_timeout_seconds),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(f"{name} must be a positive integer")
    planner_config: dict[str, Any] = {"mode": planner}
    if planner == "llm":
        resolved_provider = provider or "deepseek"
        if resolved_provider not in LLM_PROVIDERS:
            raise ValueError(
                f"provider must be one of: {', '.join(LLM_PROVIDERS)}"
            )
        planner_config["provider"] = resolved_provider
        planner_config["model"] = model or DEFAULT_LLM_MODELS[resolved_provider]
    config = {
        "target": {"url": target},
        "scope": {
            "destructive_actions": execution_profile == "autonomous",
        },
        "goal": {"description": goal},
        "policy": {"execution_profile": execution_profile},
        "runtime": {
            "max_steps": max_steps,
            "worker_count": worker_count,
            "max_run_seconds": max_run_seconds,
            "request_timeout_seconds": request_timeout_seconds,
            "artifact_dir": ".run_results",
        },
        "planner": planner_config,
    }
    if roe_path is not None:
        config["roe_rs"] = {
            "enabled": True,
            "roe_path": roe_path,
            "model": DEFAULT_ROE_RS_MODEL,
            "base_url": DEFAULT_ROE_RS_BASE_URL,
            "timeout_seconds": 120,
            "decision_model": False,
            "max_text_chars": 65536,
            "max_text_line_chars": 4096,
        }
    return config


def _read_config(path: str | Path) -> tuple[Path, dict[str, Any]]:
    config_path = Path(path)
    if not config_path.is_file():
        raise ValueError(f"config file not found: {config_path}")
    try:
        config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(f"invalid YAML: {exc}") from exc
    if not isinstance(config, dict):
        raise TypeError("config must contain a YAML mapping")
    if "_template_snapshot" in config:
        raise ValueError("_template_snapshot is reserved for resume metadata")
    return config_path, config


def inspect_config(path: str | Path) -> dict[str, Any]:
    """Validate the user-facing config contract without starting a run."""
    config_path, config = _read_config(path)
    if config.get("kind") == DEFENSE_AGENT:
        return DefenseAgent.load(config_path, config).summary()
    if config.get("kind") == DEFENSE_REPLAY:
        return DefenseReplay.load(config_path, config).summary()
    if config.get("kind") == DEFENSE_INVESTIGATION:
        return DefenseInvestigation.load(config_path, config).summary()
    summary = _inspect_loaded(config_path, config, check_roe_file=True)
    if "mission" in config:
        raise ValueError("legacy mission configuration has no ARTEX task adapter")
    return summary


def _inspect_loaded(
    config_path: Path, config: dict[str, Any], *, check_roe_file: bool,
) -> dict[str, Any]:
    if {"operation_plan", "pre_report", "approval_record"}.intersection(config):
        raise ValueError("operation inputs require separate --pre-report and --approval-record files")
    if isinstance(config.get("target"), dict) and config["target"].get("kind") == "vm":
        raise ValueError("legacy VM targets have no ARTEX task adapter")
    try:
        target = config["target"]["url"]
        scope = config.get("scope", {})
        goal, task_description, template_id = resolve_task_goal(config)
        runtime = config["runtime"]
    except (KeyError, TypeError) as exc:
        raise ValueError(f"missing required config field: {exc}") from exc
    if not isinstance(goal, str) or not goal.strip():
        raise ValueError("goal.description must be a non-empty string")
    goals = config.get("goal", {}).get("goals", [])
    if (not isinstance(goals, list)
            or any(not isinstance(item, str) or not item.strip() for item in goals)
            or len(set(goals)) != len(goals)):
        raise ValueError("goal.goals must be a list of distinct non-empty strings")
    if not isinstance(scope, dict):
        raise TypeError("scope must be a mapping")
    if not isinstance(target, str):
        raise TypeError("target.url must be a non-empty string")
    scheme, host, port = _target_parts(target)
    validate_legacy_http_scope(scope, derive_target_scope(target))
    if not isinstance(runtime, dict) or type(runtime.get("max_steps")) is not int:
        raise TypeError("runtime.max_steps must be an integer")
    if runtime["max_steps"] < 1:
        raise ValueError("runtime.max_steps must be at least 1")
    if type(runtime.get("unbounded_steps", False)) is not bool:
        raise TypeError("runtime.unbounded_steps must be a boolean")
    for field, default, minimum in (("worker_count", 1, 1),
                                    ("max_run_seconds", 0, 0),
                                    ("request_timeout_seconds", 10, 1)):
        value = runtime.get(field, default)
        if type(value) is not int or value < minimum:
            raise ValueError(f"runtime.{field} must be an integer >= {minimum}")
    coalesce = runtime.get("planner_coalesce_seconds", 0.0)
    if (type(coalesce) not in (int, float) or not math.isfinite(coalesce)
            or not 0 <= coalesce <= 1):
        raise ValueError("runtime.planner_coalesce_seconds must be between 0 and 1")
    heartbeat = runtime.get("planner_heartbeat_seconds", 0.0)
    if (type(heartbeat) not in (int, float) or not math.isfinite(heartbeat)
            or heartbeat < 0):
        raise ValueError("Planner heartbeat 간격은 0 이상 유한한 숫자여야 합니다")
    resident = runtime.get("resident_planner", False)
    if type(resident) is not bool:
        raise ValueError("runtime.resident_planner는 참 또는 거짓이어야 합니다")
    if resident and heartbeat <= 0:
        raise ValueError("상주 Planner에는 양수 heartbeat 간격이 필요합니다")
    planner = config.get("planner", {})
    if not isinstance(planner, dict) or planner.get("mode", "state_based") not in PLANNER_MODES:
        raise ValueError(f"planner.mode must be one of: {', '.join(PLANNER_MODES)}")
    planner_mode = planner.get("mode", "state_based")
    expected_http_status = goal_expected_http_status(config, planner_mode)
    constraints = goal_constraints(config)
    http_rules, query_variants = http_scope_options(config)
    if constraints and planner_mode != "llm":
        raise ValueError("goal.constraints require an LLM planner")
    provider = planner.get("provider")
    model = planner.get("model")
    if planner_mode == "llm":
        provider = provider or "deepseek"
        if provider not in LLM_PROVIDERS:
            raise ValueError(f"planner.provider must be one of: {', '.join(LLM_PROVIDERS)}")
        model = model or DEFAULT_LLM_MODELS[provider]
        if not isinstance(model, str) or not model.strip():
            raise ValueError("planner.model must be a non-empty string")
    response_filter = (
        read_filter_config(config.get("roe_rs"), base_dir=config_path.resolve().parent)
        if check_roe_file else parse_filter_settings(config.get("roe_rs"))
    )
    if review_planner_response_enabled(config) and (planner_mode != "llm" or response_filter is None):
        raise ValueError("policy.review_planner_response requires an LLM planner and enabled roe_rs")
    execution_profile = resolve_execution_profile(config)
    destructive_actions = bool(
        scope.get("destructive_actions", execution_profile == "autonomous")
    )
    summary = {
        "config": str(config_path),
        "target": target,
        "goal": goal,
        "task_description": task_description or f"HTTP assessment of {target}",
        "template_id": template_id,
        "goals": goals or [goal],
        "constraints": [{"kind": kind, "text": text}
                        for kind, text in constraints],
        "scope": {
            "hosts": [host],
            "protocols": [scheme],
            "ports": [port],
            "destructive_actions": destructive_actions,
            "http_rules": [rule.to_dict() for rule in http_rules],
            "allow_read_query_value_variants": query_variants,
        },
        "planner": planner_mode,
        "provider": provider if planner_mode == "llm" else None,
        "model": model if planner_mode == "llm" else None,
        "roe_rs_model": (
            response_filter.model if response_filter is not None else None
        ),
        "max_steps": runtime["max_steps"],
        "unbounded_steps": runtime.get("unbounded_steps", False),
        "worker_count": runtime.get("worker_count", 1),
        "planner_coalesce_seconds": coalesce,
        "planner_heartbeat_seconds": heartbeat,
        "resident_planner": resident,
        "execution_profile": execution_profile,
    }
    continuation = config.get("continuation_instruction")
    if isinstance(continuation, str) and continuation.strip():
        summary["continuation_instruction"] = continuation.strip()
    if expected_http_status is not None:
        summary["expected_http_status"] = expected_http_status
    return summary


def _print_inspection(summary: dict[str, Any]) -> None:
    scope = summary["scope"]
    print(f"Config:    {summary['config']}")
    print(f"Target:    {summary['target']}")
    print(f"Goal:      {summary['goal']}")
    if "expected_http_status" in summary:
        print(f"Expected HTTP status: {summary['expected_http_status']}")
    print(f"Planner:   {summary['planner']}")
    if summary.get("provider"):
        print(f"Provider:  {summary['provider']}")
        print(f"Model:     {summary['model']}")
    if summary.get("roe_rs_model"):
        print(f"ROE-RS:    {summary['roe_rs_model']}")
    print(f"Scope:     {', '.join(scope['protocols'])}://{', '.join(scope['hosts'])}:{', '.join(map(str, scope['ports']))}")
    print(f"Boundary:  {'state-changing actions may be proposed' if scope['destructive_actions'] else 'read-only first; state-changing actions blocked or require approval'}")
    print(f"Run limit: {summary['max_steps']} steps ({summary['execution_profile']})")
    print(f"Workers:   {summary['worker_count']}")


def _init(args: argparse.Namespace) -> int:
    output = Path(args.output)
    if output.exists() and not args.force:
        raise ValueError(f"refusing to overwrite existing file: {output} (use --force)")
    roe_output = output.with_suffix(".roe.txt")
    config = _starter_config(
        args.target,
        args.goal,
        args.planner,
        provider=getattr(args, "provider", None),
        model=getattr(args, "model", None),
        execution_profile=getattr(args, "execution_profile", "autonomous"),
        max_steps=getattr(args, "max_steps", 10),
        worker_count=getattr(args, "worker_count", 4),
        max_run_seconds=getattr(args, "max_run_seconds", 900),
        request_timeout_seconds=getattr(args, "request_timeout_seconds", 10),
        roe_path=roe_output.name,
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    created_roe = not roe_output.exists()
    if created_roe:
        roe_output.write_text(DEFAULT_ROE_RS_POLICY, encoding="utf-8")
    output.write_text(yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8")
    print(f"Created {output}")
    print(f"{'Created' if created_roe else 'Using existing'} {roe_output}")
    print(f"Next: tempera check {output}")
    return 0


def _check(args: argparse.Namespace) -> int:
    summary = inspect_config(args.config)
    if args.as_json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    elif summary.get("kind") == DEFENSE_AGENT:
        print(f"Defense agent configuration is valid ({summary['provider']}/{summary['model']}).")
    elif summary.get("kind") == DEFENSE_REPLAY:
        print(f"Rule and local log files are valid ({summary['engine']}).")
    elif summary.get("kind") == DEFENSE_INVESTIGATION:
        if summary.get("source_kind") == "splunk":
            print("Splunk investigation search configuration is valid.")
        else:
            print(f"Investigation inputs are valid ({summary['selected']} selected events).")
    else:
        _print_inspection(summary)
        print("\nReady to run.")
    return 0


def _template(args: argparse.Namespace) -> int:
    workspace = Path(args.workspace)
    if args.template_action in ("add", "update", "delete"):
        workspace.mkdir(parents=True, exist_ok=True)
    database = workspace / "templates.sqlite3"
    if args.template_action != "add" and not database.is_file():
        raise ValueError(f"template workspace not found: {database}")
    store = TaskStore(database, readonly=args.template_action in ("list", "show"))
    if args.template_action == "add":
        template_id = store.add_template(args.name, args.description, args.goal)
        result = store.get_template(template_id)
    elif args.template_action == "list":
        result = {"templates": store.list_templates()}
    elif args.template_action == "show":
        result = store.get_template(args.template_id)
    elif args.template_action == "update":
        result = store.update_template(args.template_id, name=args.name,
                                       description=args.description, goal=args.goal)
    else:
        store.delete_template(args.template_id)
        result = {"deleted": args.template_id}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0





def _run(args: argparse.Namespace) -> int:
    if args.recheck_finding and (args.publish_only is not None or args.file_review is not None):
        raise ValueError("--recheck-finding requires a VM configuration run")
    paths = (args.config, args.resume, args.publish_only, args.file_review, args.operation_template,
             args.artifact_store, args.pre_report, args.approval_record)
    if any(value is not None and not value.strip() for value in paths):
        raise ValueError("run paths must not be empty")
    if args.publish_only is not None:
        if any((args.config, args.resume, args.pre_report, args.approval_record, args.operation_template, args.artifact_store, args.file_review)):
            raise ValueError("--publish-only takes an existing run directory, not new inputs")
        from tempera.agent.runner import load_assessment_config_ref
        from tempera.report.report import publish

        directory = Path(args.publish_only)
        report = publish(directory, load_assessment_config_ref(directory)["task_id"])
        print(json.dumps({"run_dir": str(report.parent), "report": str(report)}) if args.as_json else report)
        return 0
    if args.file_review is not None:
        raise ValueError("the ARTEX artifact review adapter is not implemented")
    config_arg = args.config
    if args.resume is not None:
        if any((args.config, args.publish_only, args.file_review, args.pre_report,
                args.approval_record, args.operation_template, args.artifact_store,
                args.recheck_finding)):
            raise ValueError("--resume takes only an existing assessment run directory")
        from tempera.agent.runner import load_assessment_config_ref

        config_arg = load_assessment_config_ref(Path(args.resume))["config_path"]
    if config_arg is None:
        raise ValueError("run requires a configuration, --file-review or --publish-only")
    config_path, config = _read_config(config_arg)
    if args.resume is not None:
        from tempera.agent.runner import load_assessment_config_ref

        snapshot = load_assessment_config_ref(Path(args.resume)).get("template_snapshot")
        if snapshot is not None:
            config["_template_snapshot"] = snapshot
    if config.get("kind") in (DEFENSE_AGENT, DEFENSE_REPLAY, DEFENSE_INVESTIGATION):
        if any((args.pre_report, args.approval_record, args.operation_template,
                args.artifact_store, args.recheck_finding)):
            raise ValueError("The defense workflow takes its inputs from the configuration file")
        if config["kind"] == DEFENSE_AGENT:
            record = DefenseAgent.load(config_path, config).run()
            if args.as_json:
                print(json.dumps(record, ensure_ascii=False, indent=2))
            else:
                print(f"Task {record['task_id']}: {record['status']} "
                      f"({len(record['observations'])} observations)")
                if record["error"]:
                    print(record["error"], file=sys.stderr)
            return 0 if record["status"] == "done" else 2
        if config["kind"] == DEFENSE_INVESTIGATION:
            record = DefenseInvestigation.load(config_path, config).run()
            if args.as_json:
                print(json.dumps(record, ensure_ascii=False, indent=2, default=str))
            else:
                print(f"Task {record['task_id']}: {record['analysis']['summary']}")
            return 0
        record = DefenseReplay.load(config_path, config).run()
        if args.as_json:
            print(json.dumps(record, ensure_ascii=False, indent=2))
        else:
            print(f"Task {record['task_id']}: {record['evaluation']['verdict']} "
                  f"({len(record['findings'])} findings)")
        return 0

    summary = _inspect_loaded(config_path, config, check_roe_file=False)
    if not isinstance(summary["target"], str):
        raise TypeError("the ARTEX task runner currently requires an HTTP URL")
    if summary["planner"] not in ("state_based", "llm") or "mission" in config:
        raise ValueError("this legacy planner or mission mode has no ARTEX task adapter")
    if any((args.pre_report, args.approval_record, args.operation_template,
            args.artifact_store, args.recheck_finding)):
        raise ValueError("the ARTEX task runner does not accept legacy operation inputs")
    from tempera.agent.runner import run_assessment, run_http_status_check

    execute = run_assessment
    if ("expected_http_status" in summary and summary["execution_profile"] == "read_only_first"
            and not summary["scope"]["destructive_actions"]):
        execute = run_http_status_check

    if args.as_json:
        # Model providers and tool adapters may emit progress messages. Keep the
        # machine-readable stdout contract stable while still preserving them.
        with redirect_stdout(sys.stderr):
            result = execute(config_path, config, summary, resume_dir=args.resume)
    else:
        result = execute(config_path, config, summary, resume_dir=args.resume)
    if error_code := result.get("error_code"):
        print(f"error: {error_code}: {result['error']}", file=sys.stderr)
    if args.as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"Task {result['task_id']}: {result['status']}")
        print(f"  Run directory: {result['run_dir']}")
        print(f"  Report:        {result['report']}")
        print(f"  Actions:       {len(result['actions'])}")
        print(f"  Open goals:    {len(result['open_goals'])}")
        if counts := result.get("intent_counts"):
            print(f"  Work:          {counts.get('done', 0)} completed, {counts.get('open', 0)} open")
    return 0 if result["goal_met"] else 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tempera",
        description="Scope-bound, evidence-first security verification for authorised targets.",
        epilog="Workflow: tempera init URL && tempera check tempera.yaml && tempera run tempera.yaml",
    )
    parser.add_argument("--version", action="store_true", help="show version and exit")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")

    init = commands.add_parser("init", help="create a scoped assessment configuration")
    init.add_argument("target", help="authorised http(s) target URL")
    init.add_argument("--output", "-o", default="tempera.yaml", help="config path (default: tempera.yaml)")
    init.add_argument(
        "--goal",
        default="Assess the authorised target and complete the stated objective.",
    )
    init.add_argument("--planner", choices=PLANNER_MODES, default="state_based")
    init.add_argument("--provider", choices=LLM_PROVIDERS, default=None)
    init.add_argument("--model", default=None, help="LLM model name")
    init.add_argument(
        "--execution-profile",
        choices=EXECUTION_PROFILES,
        default="autonomous",
    )
    init.add_argument("--max-steps", type=int, default=10)
    init.add_argument("--worker-count", type=int, default=4)
    init.add_argument("--max-run-seconds", type=int, default=900)
    init.add_argument("--request-timeout-seconds", type=int, default=10)
    init.add_argument("--force", action="store_true", help="replace an existing config file")

    check = commands.add_parser("check", help="validate config and show its execution boundary")
    check.add_argument("config", help="assessment YAML file")
    check.add_argument("--json", action="store_true", dest="as_json", help="write the summary as JSON")

    recon = commands.add_parser("recon", help="scan one IP and record linked asset candidates")
    recon.add_argument("seed_ip", help="the only IP that receives active probes")
    recon.add_argument("--database", default="recon.sqlite")
    recon.add_argument("--task-id", help="defaults to ip:<canonical IP>")
    recon.add_argument("--ports", default="1-65535")
    recon.add_argument("--timeout", type=float, default=0.4)
    recon.add_argument("--workers", type=int, default=256)
    recon.add_argument("--max-names", type=int, default=256)
    recon.add_argument("--management-access", choices=("none", "configured"),
                       default="none", help="use configured read-only management sources")
    recon.add_argument("--deny-tool", action="append", default=[],
                       help="deny a named Recon collector; may be repeated")
    recon.add_argument("--deny-capability", action="append", default=[],
                       choices=("active_network", "network_scan", "dns", "management", "local_host"),
                       help="deny a collection capability; may be repeated")

    follow = commands.add_parser("recon-follow", help="preview or explicitly scan discovered IPs")
    follow.add_argument("--database", default="recon.sqlite")
    follow.add_argument("--task-id", required=True, help="initial IP recon task")
    follow.add_argument("--allow-related-ip-scan", action="store_true")
    selection = follow.add_mutually_exclusive_group()
    selection.add_argument("--follow-ip", action="append", default=[],
                           help="scan one IP from the initial candidate list; may be repeated")
    selection.add_argument("--all-related-ips", action="store_true",
                           help="scan every candidate, bounded by depth and target limits")
    follow.add_argument("--max-depth", type=int, default=1)
    follow.add_argument("--max-targets", type=int, default=32)
    follow.add_argument("--expected-report-ref", help="initial report record_id reviewed by operator")
    follow.add_argument("--ports", default="1-65535")
    follow.add_argument("--timeout", type=float, default=0.4)
    follow.add_argument("--workers", type=int, default=256)
    follow.add_argument("--max-names", type=int, default=256)
    follow.add_argument("--management-access", choices=("none", "configured"), default="none")
    follow.add_argument("--deny-tool", action="append", default=[])
    follow.add_argument("--deny-capability", action="append", default=[],
                        choices=("active_network", "network_scan", "dns", "management", "local_host"))

    run = commands.add_parser("run", aliases=["scan"], help="run one approved assessment configuration")
    run.add_argument("config", nargs="?", help="assessment YAML file")
    run.add_argument("--pre-report", help="stage 3 offline DNS report (JSON)")
    run.add_argument("--approval-record", help="separate JSON record in the local operator approval directory")
    run.add_argument("--operation-template", help="goal and constraints JSON, used with a report and approval")
    run.add_argument("--artifact-store", help="existing store containing the approved file citations")
    run.add_argument("--file-review", metavar="RUN_DIR", help="review approved files without a target configuration")
    run.add_argument("--publish-only", metavar="RUN_DIR", help="publish the already committed report without starting work")
    run.add_argument("--resume", metavar="RUN_DIR", help="continue an existing ARTEX task")
    run.add_argument("--json", action="store_true", dest="as_json", help="write final state as JSON to stdout")
    run.add_argument("--recheck-finding", nargs=2, metavar=("INITIAL_RUN_DIR", "FINDING_ID"),
                     help="schedule a local recheck from the approved VM review result")
    finding = commands.add_parser("finding", help="show a recorded ARTEX finding")
    finding.add_argument("run_dir", help="ARTEX task run directory")
    finding.add_argument("finding_id", type=int, help="recorded finding ID")
    work = commands.add_parser("work", help="read committed local work history as JSON")
    work.add_argument("run_dir", help="existing local run directory or defense replay workspace")
    work_filter = work.add_mutually_exclusive_group()
    work_filter.add_argument("--job", help="job ID from the run's history")
    work_filter.add_argument("--task", type=int, help="task ID from the defense replay workspace")
    work_filter.add_argument("--agent-task", type=int, help="task ID from the defense agent workspace")
    work_filter.add_argument("--investigation-task", type=int,
                             help="task ID from the defense investigation workspace")
    work_filter.add_argument("--assessment-task", type=int,
                             help="task ID from the ARTEX assessment run")
    task = commands.add_parser("task", help="inspect or control an ARTEX task")
    task.add_argument("run_dir", help="ARTEX task run directory")
    task.add_argument("action", choices=("show", "pause", "resume", "reopen-intent", "stop-intent", "abandon-goal",
                                         "add-constraint", "update-constraint", "delete-constraint"))
    task.add_argument("node_id", nargs="?", type=int, help="intent, goal or constraint ID")
    task.add_argument("--kind", choices=("allow", "deny"), help="constraint operation kind")
    task.add_argument("--text", help="constraint text")

    template = commands.add_parser("template", help="manage reusable ARTEX task templates")
    template.add_argument("--workspace", default=".run_results",
                          help="artifact workspace containing templates.sqlite3")
    template_commands = template.add_subparsers(dest="template_action", required=True)
    template_add = template_commands.add_parser("add")
    template_add.add_argument("name")
    template_add.add_argument("description")
    template_add.add_argument("goal")
    template_commands.add_parser("list")
    for action in ("show", "delete"):
        item = template_commands.add_parser(action)
        item.add_argument("template_id", type=int)
    template_update = template_commands.add_parser("update")
    template_update.add_argument("template_id", type=int)
    template_update.add_argument("--name")
    template_update.add_argument("--description")
    template_update.add_argument("--goal")

    archive = commands.add_parser("archive", help="export a paused or finished ARTEX task")
    archive.add_argument("run_dir", help="existing ARTEX assessment run")
    archive.add_argument("output", help="new .tar.gz package path")
    restore = commands.add_parser("restore", help="verify and restore an ARTEX task package")
    restore.add_argument("package", help="existing ARTEX .tar.gz package")
    restore.add_argument("destination", help="new run directory")
    ask = commands.add_parser("ask", help="ask a read-only question about a stored ARTEX task")
    ask.add_argument("run_dir", help="existing ARTEX assessment run")
    ask.add_argument("--history", action="store_true", help="show stored side-question answers")
    ask.add_argument("--session", default="main", help="existing side-question session ID")
    ask.add_argument("--finding-id", type=int, help="limit the question to one Finding")
    ask.add_argument("--token-budget", type=int,
                     help="보조 질문 세션의 누적 보고 토큰 한도")
    ask.add_argument("--new-session", action="store_true", help="create an independent session")
    ask.add_argument("--sessions", action="store_true", help="list side-question sessions")
    ask.add_argument("question", nargs="?", help="question answered from committed observations")
    review = commands.add_parser("review-candidate", help="review one stored scanner candidate without actions")
    review.add_argument("candidate", help="candidate JSON file with bounded evidence excerpts")
    review.add_argument("--provider", required=True, choices=LLM_PROVIDERS)
    review.add_argument("--model", help="model name")
    review.add_argument("--base-url", help="provider URL where supported")
    review.add_argument("--run-dir", help="save the review under an ARTEX task")
    reviews = commands.add_parser("candidate-reviews", help="list stored offensive candidate reviews")
    reviews.add_argument("run_dir")
    closed_loop = commands.add_parser("closed-loop", help="compare offline labeled detection rules")
    closed_loop.add_argument("input", help="JSON file containing rules and JSONL datasets")
    closed_loop.add_argument("--run-dir", help="store result under an ARTEX assessment run")
    closed_loop.add_argument("--finding-id", type=int)
    closed_loop.add_argument("--evidence-version", type=int)
    closed_results = commands.add_parser("closed-loop-results", help="list saved Finding evaluations")
    closed_results.add_argument("run_dir")
    closed_results.add_argument("finding_id", type=int)
    hunt_match = commands.add_parser("hunt-match", help="match saved threat leads to inventory")
    hunt_match.add_argument("input", help="JSON file containing reports and assets")
    hunt_verify = commands.add_parser("hunt-verify", help="verify hunt stages against Splunk evidence")
    hunt_verify.add_argument("workspace", help="defense investigation workspace")
    hunt_verify.add_argument("task_id", type=int)
    hunt_verify.add_argument("design", help="JSON hunt stage design")
    traffic = commands.add_parser("traffic", help="list filtered HTTP captures for a run")
    traffic.add_argument("run_dir")
    intercept = commands.add_parser("intercept", help="manage HTTP action intercept rules and approvals")
    intercept.add_argument("run_dir")
    intercept_commands = intercept.add_subparsers(dest="intercept_command", required=True)
    intercept_add = intercept_commands.add_parser("add")
    intercept_add.add_argument("--priority", type=int, default=0)
    intercept_add.add_argument("--match-type", required=True,
                               choices=("exact", "contains", "regex"))
    intercept_add.add_argument("--pattern", required=True)
    intercept_add.add_argument("--action", required=True, choices=("allow", "deny", "ask"))
    intercept_commands.add_parser("rules")
    intercept_commands.add_parser("pending")
    intercept_decide = intercept_commands.add_parser("decide")
    intercept_decide.add_argument("pending_id", type=int)
    intercept_decide.add_argument("--allow", action="store_true")
    intercept_decide.add_argument("--deny", action="store_true")
    purple = commands.add_parser("purple-replay", help="record an offline Finding defense replay")
    purple.add_argument("run_dir")
    purple.add_argument("finding_id", type=int)
    purple.add_argument("--rule", help="ARTEX v1 event-filter rule file")
    purple.add_argument("--target-logs", help="target event log file")
    purple.add_argument("--control-logs", help="control event log file")
    purple.add_argument("--evidence-version", type=int)
    purple.add_argument("--notes", default="")
    purple.add_argument("--list", action="store_true")
    purple_compare = commands.add_parser("purple-compare", help="compare two offline defense replays")
    purple_compare.add_argument("run_dir")
    purple_compare.add_argument("finding_id", type=int)
    purple_compare.add_argument("before_id", type=int)
    purple_compare.add_argument("after_id", type=int)
    defensive_case = commands.add_parser(
        "defensive-case", help="Finding에 방어 사례와 탐지 규칙을 저장합니다"
    )
    defensive_case.add_argument("run_dir")
    defensive_case.add_argument("finding_id", type=int)
    defensive_case.add_argument("--name", required=True)
    defensive_case.add_argument("--stage", dest="stages", action="append", required=True)
    defensive_case.add_argument("--rule", required=True)
    defensive_case.add_argument("--required-field", dest="required_fields", action="append",
                                default=[])
    defensive_cases = commands.add_parser(
        "defensive-cases", help="Finding의 방어 사례를 조회합니다"
    )
    defensive_cases.add_argument("run_dir")
    defensive_cases.add_argument("finding_id", type=int)
    defensive_case_eval = commands.add_parser(
        "defensive-case-eval", help="방어 사례의 대상·대조 로그를 평가합니다"
    )
    defensive_case_eval.add_argument("run_dir")
    defensive_case_eval.add_argument("case_id", type=int)
    defensive_case_eval.add_argument("target_logs")
    defensive_case_eval.add_argument("control_logs")
    defensive_case_eval.add_argument("--evidence-version", type=int)
    defense_report = commands.add_parser(
        "defense-report", help="Finding의 방어 검증 보고서를 생성합니다"
    )
    defense_report.add_argument("run_dir")
    defense_report.add_argument("finding_id", type=int)
    defense_report.add_argument("--output")
    skill = commands.add_parser("skill", help="list or read bundled ARTEX skill sources")
    skill.add_argument("name", nargs="?", help="skill name to read")
    mcp = commands.add_parser("mcp", help="discover or explicitly call a remote MCP tool")
    mcp.add_argument("--server", required=True, help="MCP server alias")
    mcp.add_argument("--url", required=True, help="HTTPS or loopback MCP endpoint")
    mcp.add_argument("--authorization-env", help="environment variable with Authorization value")
    mcp.add_argument("--tool", help="discovered tool name to call")
    mcp.add_argument("--arguments", help="JSON object of tool arguments")
    mcp.add_argument("--approve", action="store_true", help="approve this one tool call")
    notification = commands.add_parser("notify-preview", help="render a Finding notification locally")
    notification.add_argument("run_dir")
    notification.add_argument("finding_id", type=int)
    outbox = commands.add_parser("notify-outbox", help="inspect queued Finding notifications")
    outbox.add_argument("run_dir")
    dispatch = commands.add_parser("notify-dispatch", help="send due Finding notifications")
    dispatch.add_argument("run_dir")
    dispatch.add_argument("--url", required=True, help="approved HTTPS webhook destination")
    dispatch.add_argument("--authorization-env", help="environment variable with Authorization value")
    dispatch.add_argument("--send", action="store_true", help="authorize this dispatch")
    enrich = commands.add_parser("enrich-domain", help="resolve one linked domain asset")
    enrich.add_argument("run_dir")
    enrich.add_argument("asset_id", type=int)
    enrich_jobs = commands.add_parser("enrich-jobs", help="list queued asset enrichment")
    enrich_jobs.add_argument("run_dir")
    enrich_due = commands.add_parser("enrich-due", help="process queued DNS enrichment")
    enrich_due.add_argument("run_dir")
    enrich_due.add_argument("--limit", type=int, default=20)
    stage_update = commands.add_parser("stage-update", help="verify and stage an offline release wheel")
    stage_update.add_argument("wheel")
    stage_update.add_argument("sums", help="SHA256SUMS file")
    stage_update.add_argument("stage_dir", help="new staging directory")
    activate = commands.add_parser("activate-update", help="activate a verified wheel slot")
    activate.add_argument("stage_dir")
    activate.add_argument("deployment_dir")
    update_attempt = commands.add_parser("update-attempt", help="record a service startup attempt")
    update_attempt.add_argument("deployment_dir")
    update_confirm = commands.add_parser("confirm-update", help="confirm a healthy updated wheel")
    update_confirm.add_argument("deployment_dir")
    update_rollback = commands.add_parser("rollback-update", help="restore the previous wheel slot")
    update_rollback.add_argument("deployment_dir")
    scenario = commands.add_parser("scenario-read", help="run a bounded read-only HTTP scenario")
    scenario.add_argument("config", help="approved assessment configuration")
    scenario.add_argument("manifest", help="JSON file with read-only HTTP steps")
    scenario_http = commands.add_parser("scenario-http", help="run an approval-gated HTTP scenario")
    scenario_http.add_argument("config", help="approved assessment configuration")
    scenario_http.add_argument("manifest", help="JSON file with HTTP steps")
    scenario_resume = commands.add_parser("scenario-resume", help="resume an approved HTTP scenario")
    scenario_resume.add_argument("run_dir")
    scenario_resume.add_argument("config", help="unchanged assessment configuration")
    serve = commands.add_parser("serve", help="serve the local authenticated task API and UI")
    serve.add_argument("--workspace", default=".run_results", help="assessment artifact workspace")
    serve.add_argument("--host", default="127.0.0.1", help="loopback address")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--token-env", default="TEMPERA_API_TOKEN",
                       help="environment variable containing the API bearer token")
    retest = commands.add_parser("retest", help="record follow-up checks for a Finding")
    retest.add_argument("run_dir", help="existing ARTEX assessment run")
    retest_commands = retest.add_subparsers(dest="retest_action", required=True)
    retest_start = retest_commands.add_parser("start")
    retest_start.add_argument("finding_id", type=int)
    retest_start.add_argument("--notes", default="")
    retest_list = retest_commands.add_parser("list")
    retest_list.add_argument("finding_id", type=int)
    retest_execute = retest_commands.add_parser("execute")
    retest_execute.add_argument("retest_id", type=int)
    retest_execute.add_argument("url", help="approved URL to recheck once")
    retest_finish = retest_commands.add_parser("finish")
    retest_finish.add_argument("retest_id", type=int)
    retest_finish.add_argument("--verdict", required=True,
                               choices=("fixed", "still_present", "inconclusive"))
    retest_finish.add_argument("--summary", required=True)
    retest_finish.add_argument("--evidence-sha256")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    configure_console_encoding()
    parser = build_parser()
    invocation = list(sys.argv[1:] if argv is None else argv)
    if invocation[:1] == ["ask"] and len(invocation) > 2:
        # argparse does not collect an optional positional after an option value.
        value_options = {"--session", "--finding-id", "--token-budget"}
        positional = []
        skip = False
        for index, value in enumerate(invocation[2:], 2):
            if skip:
                skip = False
            elif value in value_options:
                skip = True
            elif not value.startswith("-"):
                positional.append(index)
        if positional:
            question_index = positional[-1]
            question = invocation.pop(question_index)
            invocation.insert(2, question)
    args = parser.parse_args(invocation)
    if args.version:
        print(f"tempera {VERSION}")
        return 0
    try:
        if args.command is None:
            if sys.stdin.isatty():
                return interactive_launcher(parser)
            print_landing()
            print("\nTEMPERA AGENT // CONTROL")
            print("  Run `tempera --help` for scriptable commands.")
            return 0
        if args.command == "init":
            return _init(args)
        if args.command == "check":
            return _check(args)
        if args.command == "recon":
            from tempera_recon import scan_ip

            report = scan_ip(args.seed_ip, database=args.database, task_id=args.task_id,
                             ports=args.ports, timeout=args.timeout, workers=args.workers,
                             max_names=args.max_names,
                             management_access=args.management_access,
                             denied_tools=tuple(args.deny_tool),
                             denied_capabilities=tuple(args.deny_capability))
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0
        if args.command == "recon-follow":
            from tempera_recon import follow_related_ips

            report = follow_related_ips(
                args.database, task_id=args.task_id,
                allow_related_ip_scan=args.allow_related_ip_scan,
                selected_ips=tuple(args.follow_ip), all_related_ips=args.all_related_ips,
                max_depth=args.max_depth, max_targets=args.max_targets,
                expected_report_ref=args.expected_report_ref,
                ports=args.ports, timeout=args.timeout, workers=args.workers,
                max_names=args.max_names, management_access=args.management_access,
                denied_tools=tuple(args.deny_tool),
                denied_capabilities=tuple(args.deny_capability),
            )
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0
        if args.command in {"run", "scan"}:
            return _run(args)
        if args.command == "finding":
            directory = Path(args.run_dir)
            database = directory / "tasks.sqlite3"
            if not database.is_file():
                raise ValueError("ARTEX task database not found")
            evidence = EvidenceStore(directory / "evidence", TaskStore(database, readonly=True))
            print(json.dumps(evidence.show_finding(args.finding_id), ensure_ascii=False, indent=2))
            return 0
        if args.command == "task":
            from tempera.agent.control import control_task

            print(json.dumps(control_task(Path(args.run_dir), args.action, args.node_id,
                                          kind=args.kind, text=args.text),
                             ensure_ascii=False, indent=2))
            return 0
        if args.command == "template":
            return _template(args)
        if args.command == "archive":
            from tempera.agent.archive import create_archive

            print(json.dumps(create_archive(Path(args.run_dir), Path(args.output)),
                             ensure_ascii=False, indent=2))
            return 0
        if args.command == "restore":
            from tempera.agent.archive import restore_archive

            print(json.dumps(restore_archive(Path(args.package), Path(args.destination)),
                             ensure_ascii=False, indent=2))
            return 0
        if args.command == "ask":
            from tempera.agent.sidequestion import (
                ask,
                create_session,
                history,
                list_sessions,
            )

            if args.token_budget is not None and (args.history or args.new_session or args.sessions):
                raise ValueError("토큰 예산은 질문을 제출할 때만 지정할 수 있습니다")
            if sum((args.history, args.new_session, args.sessions)) > 1:
                raise ValueError("choose one side-question operation")
            if args.new_session:
                if args.question is not None:
                    raise ValueError("--new-session does not take a question")
                result = create_session(Path(args.run_dir))
            elif args.sessions:
                if args.question is not None:
                    raise ValueError("--sessions does not take a question")
                result = {"sessions": list_sessions(Path(args.run_dir))}
            elif args.history:
                if args.question is not None:
                    raise ValueError("--history does not take a question")
                result = {"exchanges": history(Path(args.run_dir), session_id=args.session)}
            else:
                if args.question is None:
                    raise ValueError("ask requires a question")
                result = ask(Path(args.run_dir), args.question, session_id=args.session,
                             finding_id=args.finding_id, token_budget=args.token_budget)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.command == "review-candidate":
            from dotenv import load_dotenv

            from tempera.agent.offensive_review import load_candidate, review_candidate
            from tempera.agent.provider import build_planner_provider

            candidate = load_candidate(Path(args.candidate).read_bytes())
            load_dotenv()
            model = build_planner_provider(
                args.provider, model=args.model or DEFAULT_LLM_MODELS[args.provider],
                api_key=os.environ.get("DEEPSEEK_API_KEY"), base_url=args.base_url,
            )
            result = review_candidate(candidate, model)
            if args.run_dir:
                from tempera.agent.offensive_store import save_review

                result = {"review": result,
                          "record": save_review(Path(args.run_dir), candidate, result)}
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.command == "candidate-reviews":
            from tempera.agent.offensive_store import list_reviews

            print(json.dumps({"reviews": list_reviews(Path(args.run_dir))},
                             ensure_ascii=False, indent=2))
            return 0
        if args.command == "closed-loop":
            from tempera_defense.closed_loop import evaluate

            raw = Path(args.input).read_bytes()
            if len(raw) > 2 * 1024 * 1024 + 64 * 1024:
                raise ValueError("closed-loop input exceeds size limit")
            data = json.loads(raw)
            if args.run_dir is None:
                if args.finding_id is not None or args.evidence_version is not None:
                    raise ValueError("stored evaluation requires --run-dir")
                result = evaluate(data)
            else:
                from tempera_defense.closed_loop_store import evaluate_for_finding

                if args.finding_id is None or args.evidence_version is None:
                    raise ValueError("stored evaluation requires Finding ID and evidence version")
                result = evaluate_for_finding(Path(args.run_dir), args.finding_id,
                                              args.evidence_version, data)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.command == "closed-loop-results":
            from tempera_defense.closed_loop_store import list_evaluations

            print(json.dumps({"evaluations": list_evaluations(Path(args.run_dir),
                                                                args.finding_id)},
                             ensure_ascii=False, indent=2))
            return 0
        if args.command == "hunt-match":
            from tempera_defense.hunting import match_trends

            raw = Path(args.input).read_bytes()
            if len(raw) > 2 * 1024 * 1024:
                raise ValueError("hunt-match input exceeds size limit")
            payload = json.loads(raw)
            if not isinstance(payload, dict) or set(payload) != {"reports", "assets"}:
                raise ValueError("hunt-match requires reports and assets")
            print(json.dumps({"reports": match_trends(payload["reports"], payload["assets"])},
                             ensure_ascii=False, indent=2))
            return 0
        if args.command == "hunt-verify":
            from tempera_defense.hunting import verify_hunt

            raw = Path(args.design).read_bytes()
            if len(raw) > 64 * 1024:
                raise ValueError("hunt design exceeds size limit")
            record = show_investigation(Path(args.workspace), args.task_id)
            print(json.dumps(verify_hunt(record["collection"], json.loads(raw)),
                             ensure_ascii=False, indent=2))
            return 0
        if args.command == "traffic":
            from tempera.agent.traffic import list_traffic

            print(json.dumps({"captures": list_traffic(Path(args.run_dir))},
                             ensure_ascii=False, indent=2))
            return 0
        if args.command == "intercept":
            from tempera.agent.intercept import (
                add_rule,
                decide_pending,
                list_pending,
                list_rules,
            )

            run_dir = Path(args.run_dir)
            if args.intercept_command == "add":
                result = add_rule(run_dir, priority=args.priority,
                                  match_type=args.match_type, pattern=args.pattern,
                                  action=args.action)
            elif args.intercept_command == "rules":
                result = {"rules": list_rules(run_dir)}
            elif args.intercept_command == "pending":
                result = {"pending": list_pending(run_dir)}
            else:
                if args.allow == args.deny:
                    raise ValueError("choose exactly one of --allow or --deny")
                result = decide_pending(run_dir, args.pending_id, approved=args.allow)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.command == "purple-replay":
            from tempera_defense.purple_replay import list_replays, replay

            if args.list:
                result = {"replays": list_replays(Path(args.run_dir), args.finding_id)}
            else:
                if (not args.rule or not args.target_logs or not args.control_logs
                        or args.evidence_version is None):
                    raise ValueError("purple-replay requires rule, both logs and evidence version")
                result = replay(Path(args.run_dir), args.finding_id,
                                Path(args.rule).read_bytes(), Path(args.target_logs).read_bytes(),
                                Path(args.control_logs).read_bytes(),
                                expected_evidence_version=args.evidence_version,
                                notes=args.notes)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.command == "purple-compare":
            from tempera_defense.purple_replay import compare_replays

            print(json.dumps(compare_replays(Path(args.run_dir), args.finding_id,
                                             args.before_id, args.after_id),
                             ensure_ascii=False, indent=2))
            return 0
        if args.command == "defensive-case":
            from tempera_defense.defensive_cases import create_case

            result = create_case(
                Path(args.run_dir), args.finding_id, args.name, args.stages,
                Path(args.rule).read_bytes(), required_fields=args.required_fields,
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.command == "defensive-cases":
            from tempera_defense.defensive_cases import list_cases

            print(json.dumps({"cases": list_cases(Path(args.run_dir), args.finding_id)},
                             ensure_ascii=False, indent=2))
            return 0
        if args.command == "defensive-case-eval":
            from tempera_defense.defensive_cases import evaluate_case

            result = evaluate_case(
                Path(args.run_dir), args.case_id, Path(args.target_logs).read_bytes(),
                Path(args.control_logs).read_bytes(),
                expected_evidence_version=args.evidence_version,
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.command == "defense-report":
            from tempera_defense.report import build_report, write_report

            if args.output:
                result = {"report": str(write_report(
                    Path(args.run_dir), args.finding_id, Path(args.output),
                ))}
            else:
                result = build_report(Path(args.run_dir), args.finding_id)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.command == "skill":
            from tempera.agent.skills import list_skills, read_skill

            result = read_skill(args.name) if args.name else {"skills": list_skills()}
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.command == "mcp":
            from tempera.agent.mcp_http import MCPClient

            authorization = (os.environ.get(args.authorization_env)
                             if args.authorization_env else None)
            if args.authorization_env and not authorization:
                raise ValueError("MCP authorization environment variable is empty")
            client = MCPClient(args.server, args.url, authorization=authorization)
            try:
                client.initialize()
                catalog = client.tools()
                if args.tool is None:
                    if args.arguments is not None or args.approve:
                        raise ValueError("MCP discovery does not take call arguments")
                    result = {"tools": catalog}
                else:
                    if not args.approve:
                        raise ValueError("MCP tool call requires --approve")
                    arguments = json.loads(args.arguments or "{}")
                    result = client.call_tool(args.tool, arguments, approved=True)
            finally:
                client.close()
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.command == "notify-preview":
            from tempera.agent.notify import preview_finding

            print(json.dumps(preview_finding(Path(args.run_dir), args.finding_id),
                             ensure_ascii=False, indent=2))
            return 0
        if args.command == "notify-outbox":
            from tempera.agent.notification_outbox import list_outbox

            print(json.dumps({"events": list_outbox(Path(args.run_dir))},
                             ensure_ascii=False, indent=2))
            return 0
        if args.command == "notify-dispatch":
            from tempera.agent.notification_outbox import dispatch_due, send_webhook

            if not args.send:
                raise ValueError("notify-dispatch requires --send")
            authorization = (os.environ.get(args.authorization_env)
                             if args.authorization_env else None)
            if args.authorization_env and not authorization:
                raise ValueError("webhook authorization environment variable is empty")
            result = dispatch_due(Path(args.run_dir), args.url,
                                  lambda payload, key: send_webhook(
                                      args.url, payload, key, authorization=authorization))
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.command == "enrich-domain":
            from tempera.agent.enrichment import enrich_domain

            print(json.dumps(enrich_domain(Path(args.run_dir), args.asset_id),
                             ensure_ascii=False, indent=2))
            return 0
        if args.command == "enrich-jobs":
            from tempera.agent.enrichment import list_jobs

            print(json.dumps({"jobs": list_jobs(Path(args.run_dir))},
                             ensure_ascii=False, indent=2))
            return 0
        if args.command == "enrich-due":
            from tempera.agent.enrichment import run_due_enrichment

            print(json.dumps(run_due_enrichment(Path(args.run_dir), limit=args.limit),
                             ensure_ascii=False, indent=2))
            return 0
        if args.command == "stage-update":
            from tempera.agent.selfupdate import stage_update

            print(json.dumps(stage_update(Path(args.wheel), Path(args.sums),
                                          Path(args.stage_dir)), ensure_ascii=False, indent=2))
            return 0
        if args.command in {"activate-update", "update-attempt", "confirm-update",
                            "rollback-update"}:
            from tempera.agent.selfupdate import (
                activate_update,
                bootstrap_update,
                confirm_update,
                rollback_update,
            )

            if args.command == "activate-update":
                result = activate_update(Path(args.stage_dir), Path(args.deployment_dir))
            elif args.command == "update-attempt":
                result = bootstrap_update(Path(args.deployment_dir))
            elif args.command == "confirm-update":
                result = confirm_update(Path(args.deployment_dir))
            else:
                result = rollback_update(Path(args.deployment_dir))
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.command == "scenario-read":
            from tempera.agent.scenario import run_readonly_scenario

            config_path, config = _read_config(args.config)
            summary = _inspect_loaded(config_path, config, check_roe_file=True)
            raw = Path(args.manifest).read_bytes()
            if len(raw) > 32 * 1024:
                raise ValueError("scenario manifest exceeds size limit")
            print(json.dumps(run_readonly_scenario(config_path, config, summary,
                                                   json.loads(raw)),
                             ensure_ascii=False, indent=2))
            return 0
        if args.command in ("scenario-http", "scenario-resume"):
            from tempera.agent.scenario import resume_http_scenario, run_http_scenario

            config_path, config = _read_config(args.config)
            summary = _inspect_loaded(config_path, config, check_roe_file=True)
            if args.command == "scenario-http":
                raw = Path(args.manifest).read_bytes()
                if len(raw) > 32 * 1024:
                    raise ValueError("scenario manifest exceeds size limit")
                result = run_http_scenario(config_path, config, summary, json.loads(raw))
            else:
                result = resume_http_scenario(Path(args.run_dir), config_path, config, summary)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.command == "serve":
            from dotenv import load_dotenv

            from tempera.agent.server import make_server

            load_dotenv()
            token = os.environ.get(args.token_env, "")
            with make_server(Path(args.workspace), token, host=args.host,
                             port=args.port) as server:
                print(f"Tempera API listening on http://{args.host}:{server.server_port}",
                      flush=True)
                try:
                    server.serve_forever()
                except KeyboardInterrupt:
                    return 0
            return 0
        if args.command == "retest":
            from tempera.evidence.retest import (
                execute_retest,
                finish_retest,
                list_retests,
                start_retest,
            )

            run_dir = Path(args.run_dir)
            if args.retest_action == "start":
                result = start_retest(run_dir, args.finding_id, args.notes)
            elif args.retest_action == "list":
                result = {"retests": list_retests(run_dir, args.finding_id)}
            elif args.retest_action == "execute":
                result = execute_retest(run_dir, args.retest_id, args.url)
            else:
                result = finish_retest(run_dir, args.retest_id, verdict=args.verdict,
                                       summary=args.summary,
                                       evidence_sha256=args.evidence_sha256)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.command == "work":
            if args.job is not None:
                raise ValueError("legacy job IDs are not part of ARTEX task history")
            if args.assessment_task is not None or (Path(args.run_dir) / "tasks.sqlite3").is_file():
                from tempera.agent.runner import show_assessment

                print(json.dumps(show_assessment(Path(args.run_dir), args.assessment_task),
                                 ensure_ascii=False, indent=2))
                return 0
            if args.investigation_task is not None:
                print(json.dumps(show_investigation(Path(args.run_dir), args.investigation_task),
                                 ensure_ascii=False, indent=2))
                return 0
            if args.agent_task is not None:
                print(json.dumps(show_agent_task(Path(args.run_dir), args.agent_task),
                                 ensure_ascii=False, indent=2))
                return 0
            if args.task is not None:
                print(json.dumps(show_replay(Path(args.run_dir), args.task), ensure_ascii=False, indent=2))
                return 0
            raise ValueError("ARTEX task database not found")
        raise ValueError(f"unsupported command: {args.command}")
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, tarfile.TarError,
            SplunkAuthError, SplunkPermissionError, SplunkSearchError,
            SplunkUnavailableError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
