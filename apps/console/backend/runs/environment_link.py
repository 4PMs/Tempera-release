"""Link a finished Agent Run to a registered environment, without guessing.

The environment id is the registered environment's name (the key the other environment tables already use as
``environment_id``). A link is written only after an explicit choice or a valid ``environment_id`` recorded by the
Agent in run.json. A host or scope match only produces *candidates*; it never links on its own.

The link lives in a Console-owned file next to the archived Run, so the Agent's own files stay as they were exported.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from console.backend.scenario_domain import scope_rules

LINK_FILE = "environment-link.json"
SOURCES = {"agent_run_json", "operator_choice", "console_run"}


def read(root: Path) -> dict[str, Any] | None:
    path = root / LINK_FILE
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 4096:
            return None
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError):
        return None
    if not isinstance(value, dict) or not isinstance(value.get("environment_id"), str) or not value["environment_id"]:
        return None
    return {"environment_id": value["environment_id"], "source": value.get("source")}


def write(root: Path, environment_id: str, source: str) -> None:
    if source not in SOURCES:
        raise ValueError("unknown link source")
    (root / LINK_FILE).write_text(
        json.dumps({"environment_id": environment_id, "source": source}, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8")


def recorded_environment_id(root: Path) -> str | None:
    """The environment id the Agent itself recorded in run.json (a hint: it must still be a registered environment)."""
    try:
        value = json.loads((root / "run.json").read_text(encoding="utf-8")).get("environment_id")
    except (OSError, ValueError, UnicodeError, AttributeError):
        return None
    return value.strip() if isinstance(value, str) and value.strip() else None


def endpoint_urls(root: Path) -> list[str]:
    """Endpoint assets the Run reached, from its task database (a native export or a console-launched Run)."""
    databases = sorted((root / "agent" / "runs").glob("*/tasks.sqlite3"))
    native = root / "tasks.sqlite3"
    if native.is_file() and not native.is_symlink():
        databases.append(native)
    urls: list[str] = []
    for database in databases:
        try:
            with closing(sqlite3.connect(f"file:{database.as_posix()}?mode=ro", uri=True, timeout=0.2)) as db:
                for (key,) in db.execute("SELECT asset_key FROM assets WHERE kind='endpoint' ORDER BY id"):
                    if isinstance(key, str) and key not in urls:
                        urls.append(key)
        except (OSError, sqlite3.Error):
            continue
    return urls


def _targets(urls: list[str]) -> list[tuple[str, int | None]]:
    seen: list[tuple[str, int | None]] = []
    for url in urls:
        item = (scope_rules.host_of(url), scope_rules.port_of(url))
        if item[0] and item not in seen:
            seen.append(item)
    return seen


def candidates(urls: list[str], environments: list[dict]) -> dict[str, Any]:
    """Registered environments that this Run's endpoints fall under: same host as the base URL, inside the agreed scope.

    More than one match, no match, or an endpoint outside the scope all leave the Run unlinked.
    """
    targets = _targets(urls)
    matches: list[dict[str, Any]] = []
    rejected: list[dict[str, str]] = []
    for environment in environments:
        name, base_url = environment.get("name"), environment.get("base_url") or ""
        if not name or not targets:
            continue
        scope = environment.get("scope") or {}
        base_host = scope_rules.host_of(base_url)
        allowed = [*(scope.get("allowed") or []), base_host]
        excluded = environment.get("excluded_hosts") or []
        ranges = scope_rules.parse_ports(scope.get("ports") or "") if scope.get("ports") else []
        reason = None
        if not any(host == base_host for host, _ in targets):
            reason = "base_url_mismatch"
        else:
            for host, port in targets:
                answer = scope_rules.verdict(host, allowed, excluded)
                if answer != "allowed":
                    reason = f"host_{answer}"
                    break
                if ranges and port is not None and not scope_rules.port_allowed(port, ranges):
                    reason = "port_outside_scope"
                    break
        if reason:
            if any(host == base_host for host, _ in targets):
                rejected.append({"environment_id": name, "reason": reason})
            continue
        matches.append({"environment_id": name, "base_url": base_url})
    state = "none" if not matches else "single" if len(matches) == 1 else "multiple"
    return {"state": state, "candidates": matches, "rejected": rejected, "auto_linked": False}
