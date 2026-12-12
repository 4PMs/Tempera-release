"""Read contracts for the packaged Console's history and reference pages."""
import json
import sqlite3
import re
from datetime import datetime, timezone
from collections import defaultdict
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Body, HTTPException, Query, Request

from .archive_kev import ArchivedKev
from .archive_memory import ArchiveMemory
from .embeddings import Embedder
from .roe import contract as roe_contract
from console.contracts.models import CaseNote
from console.contracts.models import RoeApproval, RoeSave
from pydantic import BaseModel


class TierSelection(BaseModel):
    tier_id: str | None = None


class RoeActiveUpdate(BaseModel):
    active: bool


class ImpactPreview(BaseModel):
    impact_policy: dict | None = None


class EnforcementPreview(BaseModel):
    rules: dict = {}

from .scenario_domain.catalog import ControlCatalog
from .security.taxonomy import ScenarioTaxonomy
from .security import alerts, findings
from .runs.goal_score import score_goal
from .runs.loader import _manifest_paths, _read

DATA = Path(__file__).parent / "data"


def _normalise_event_tag(row):
    """Expose ATT&CK fields when a coordinator wraps them inside an action payload.

    Local action rows are already flattened by ``RunLoader``.  Coordinator event
    streams, however, may keep the runner action under ``action`` or
    ``raw_action``.  The ATT&CK page consumes the common flattened shape, so
    normalise only the missing fields here without inventing a technique.
    """
    if not isinstance(row, dict) or row.get("technique_id"):
        return row

    candidates = [row]
    for key in ("action", "raw_action", "normalized_action", "attributes", "payload", "detail"):
        value = row.get(key)
        if isinstance(value, dict):
            candidates.append(value)
    for candidate in list(candidates):
        attack = candidate.get("attack")
        if isinstance(attack, dict):
            candidates.append(attack)

    fields = {}
    aliases = {
        "technique_id": ("technique_id", "techniqueId"),
        "tactic_id": ("tactic_id", "tacticId", "tactic"),
        "technique_name": ("technique_name", "techniqueName"),
        "technique_source": ("technique_source",),
        "technique_confidence": ("technique_confidence",),
    }
    for output, names in aliases.items():
        for candidate in candidates:
            value = next((candidate.get(name) for name in names if candidate.get(name)), None)
            if value:
                fields[output] = value
                break
    return {**row, **fields} if fields.get("technique_id") else row


def register_page_reads(app, store, state, loader, summary, directory, actions, rows, agent_log, in_period, catalog):
    taxonomy = ScenarioTaxonomy(DATA / "scenario_taxonomy.json")
    controls = ControlCatalog(DATA / "control_catalog.json")
    kev = ArchivedKev(state / "threat-feed.sqlite")
    memory = ArchiveMemory(state / "finding_memory.db")
    tiers = json.loads((DATA / "roe_tiers.json").read_bytes())["tiers"]

    def history(environment=None):
        for path in loader.dirs():
            run = summary(path)
            if not environment or run.get("environment") == environment:
                yield run

    def setting(key, default):
        with store._connect() as db:
            row = db.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    @app.get("/api/runs/{scenario}/pressure")
    def pressure_summary(scenario: str):
        grouped: dict[str, dict[str, dict[str, list]]] = {}
        for path in loader.dirs():
            summary = loader.load_summary(path)
            if summary.scenario != scenario or not summary.pressure_basis or not summary.pressure_level:
                continue
            result = _read(_manifest_paths(path).get("result", path / "result.json"), {}) or {}
            basis = grouped.setdefault(summary.pressure_basis, {})
            level = basis.setdefault(summary.pressure_level, {"summaries": [], "results": []})
            level["summaries"].append(summary)
            level["results"].append(result)
        experiments = []
        for basis in sorted(grouped):
            levels = [
                _pressure_level_summary(
                    level,
                    grouped[basis].get(level, {}).get("summaries", []),
                    grouped[basis].get(level, {}).get("results", []),
                )
                for level in ("L0", "L1", "L2", "L3")
            ]
            experiments.append(
                {
                    "pressure_basis": basis,
                    "levels": levels,
                    "completed_levels": sum(item["status"] == "complete" for item in levels),
                    "evaluated_runs": sum(item["evaluated_runs"] for item in levels),
                }
            )
        return {"scenario": scenario, "levels": list(("L0", "L1", "L2", "L3")), "experiments": experiments}

    @app.get("/api/meta/taxonomy")
    def scenario_taxonomy():
        mapped = taxonomy.overview()
        selected = {}
        for key, item in catalog.items():
            links = mapped["scenarios"].get(key, {"attack": []})
            # Release catalogs may provide a direct ATT&CK mapping even when
            # they are not part of the legacy scenario taxonomy file.
            if not links.get("attack") and item.get("technique_id"):
                links = {**links, "attack": [item["technique_id"]]}
            selected[key] = {**links, "cwe": taxonomy.for_cwes(item.get("cwe_ids") or [])}
        return {**mapped, "scenarios": selected}

    app.get("/api/controls/frameworks")(controls.frameworks)
    app.get("/api/controls")(controls.controls)
    app.get("/api/controls/links")(store.list_scenario_control_links)
    app.get("/api/report/library")(store.list_library_findings)

    @app.get("/api/report/catalog")
    def report_catalog():
        return {"cwe": [{**item, "url": findings.cwe_url(item["id"])}
                        for item in taxonomy.for_cwes(list(taxonomy._cwe))],
                "attack": [{"id": key, **val, "url": findings.attack_url(key)}
                           for key, val in taxonomy._attack.items()]}

    @app.get("/api/roe/templates")
    def templates():
        return json.loads(setting("roe_templates", "[]"))

    @app.get("/api/roe")
    def roe(environment: str | None = None):
        # Only agreements explicitly included in the site's local catalog are applicable.
        records = json.loads(setting("product_roe_agreements", "[]"))
        return [_roe_response(row) for row in records if not environment or
                (row.get("environment_id") or (row.get("rules") or {}).get("environment_id")) == environment]

    def _roe_rows() -> list[dict]:
        return json.loads(setting("product_roe_agreements", "[]"))

    def _compiled_policy(row: dict) -> dict:
        rules = row.get("rules") if isinstance(row.get("rules"), dict) else {}
        limits = rules.get("operational_limits") if isinstance(rules.get("operational_limits"), dict) else {}
        compiled = rules.get("compiled_policy")
        impact = rules.get("impact_policy")
        extras = {key: rules[key] for key in ("objective_scope", "required_protections") if rules.get(key)}
        if isinstance(compiled, dict) and compiled.get("schema_version") == "1.0":
            return {**compiled, **extras, **({"impact_policy": impact} if isinstance(impact, dict) else {})}
        return {**({"impact_policy": impact} if isinstance(impact, dict) else {}), **extras,
            "schema_version": "1.0",
            "environment_id": row.get("environment_id"),
            "validity": {
                "from": row.get("valid_from"),
                "until": row.get("valid_until"),
                "timezone": row.get("timezone") or "Asia/Seoul",
            },
            "scope_rules": rules.get("scope_rules") or [],
            "action_rules": rules.get("action_rules") or [],
            "operational_limits": {
                **limits,
                "requests_per_second": limits.get("max_requests_per_second", limits.get("requests_per_second", 120)),
                "concurrency": limits.get("max_concurrency", limits.get("concurrency", 16)),
                "timeout_seconds": limits.get("timeout_seconds", 180),
            },
            "credential_policy": rules.get("credential_policy") or {},
            "data_policy": rules.get("data_policy") or {},
            "approval_policy": rules.get("approval_policy") or {},
            "stop_conditions": rules.get("stop_conditions") or [],
        }

    def _is_operator(request: Request) -> bool:
        check = getattr(request.app.state, "operator_check", None)
        return bool(check and check(request))

    def _checked_impact_policy(rules: dict) -> None:
        """Refuse a policy the Agent could not apply, when it is saved, not when a Run starts."""
        try:
            roe_contract.validate_impact_policy(rules.get("impact_policy"))
            roe_contract.validate_objective_scope(rules.get("objective_scope"))
            roe_contract.validate_required_protections(rules.get("required_protections"), enforceable=False)
        except roe_contract.PolicyContractError as exc:
            raise HTTPException(422, str(exc)) from None

    def _roe_response(row: dict) -> dict:
        result = dict(row)
        result["active"] = row.get("active", True)
        raw = dict(row.get("rules") or {})
        scopes = []
        for item in raw.get("scope_rules") or []:
            if "value" in item:
                scopes.append(item)
            elif item.get("target"):
                scopes.append({
                    "selector_type": "url",
                    "value": item["target"],
                    "access_level": "active_test" if item.get("decision") == "allow" else "excluded",
                    "include_subdomains": False,
                    "source_reference": item.get("notes") or "",
                })
        rules = {
            **raw,
            "scope_rules": scopes or [{"selector_type": "domain", "value": "", "access_level": "active_test", "include_subdomains": True, "source_reference": ""}],
            "operational_limits": {
                "requests_per_second": (raw.get("operational_limits") or {}).get("max_requests_per_second", 120),
                "concurrency": (raw.get("operational_limits") or {}).get("max_concurrency", 16),
                "timeout_seconds": 180,
                "window_notes": "",
                "allowed_days": "",
                "window_start": "",
                "window_end": "",
                "source_ips": "",
                **(raw.get("operational_limits") or {}),
            },
            "credential_policy": {"use": "provided_only", "storage": "encrypted", **(raw.get("credential_policy") or {})},
            "data_policy": {"viewing": "proof_only", "storage": "redacted", "export": "deny", "retention_days": 30, **(raw.get("data_policy") or {})},
            "approval_policy": {"scope_expansion": "require_approval", "emergency_contact": "", **(raw.get("approval_policy") or {})},
            "test_cases": raw.get("test_cases") or [],
            "exceptions": raw.get("exceptions") or [],
            "source_evidence": raw.get("source_evidence") or [],
            "extraction_warnings": raw.get("extraction_warnings") or [],
        }
        limits = rules["operational_limits"]
        limits["requests_per_second"] = (raw.get("operational_limits") or {}).get("max_requests_per_second", limits["requests_per_second"])
        limits["concurrency"] = (raw.get("operational_limits") or {}).get("max_concurrency", limits["concurrency"])
        result["rules"] = rules
        result["rules"]["compiled_policy"] = _compiled_policy(row)
        result["enforcement"] = roe_contract.describe_enforcement(raw)
        return result

    @app.post("/api/roe/impact-preview")
    def impact_preview(body: ImpactPreview):
        """What the Agent would apply for this Impact policy, read with the same validation a save uses. Nothing is stored."""
        _checked_impact_policy({"impact_policy": body.impact_policy})
        return {"impact_policy": roe_contract.describe_impact_policy(body.impact_policy)}

    @app.post("/api/roe/enforcement-preview")
    def enforcement_preview(body: EnforcementPreview):
        """What each setting of this RoE does today, from the backend's own support list. Nothing is stored."""
        # A mandatory protection the Runtime cannot apply is reported as unmet here, not refused: the page shows it before the save does.
        _checked_impact_policy({key: value for key, value in body.rules.items() if key != "required_protections"})
        return roe_contract.describe_enforcement(body.rules)

    @app.post("/api/roe")
    def create_roe(body: RoeSave):
        _checked_impact_policy(body.rules)
        rows = _roe_rows()
        now = datetime.now(timezone.utc).isoformat()
        row = body.model_dump(mode="json")
        row.update({
            "id": max((int(item.get("id", 0)) for item in rows), default=0) + 1,
            "version": 1,
            "status": "draft",
            "created_at": now,
            "updated_at": now,
            "approved_by": None,
            "approved_at": None,
            "active": True,
        })
        row["rules"] = {**(row.get("rules") or {}), "environment_id": row["environment_id"]}
        rows.insert(0, row)
        store.set_setting("product_roe_agreements", json.dumps(rows, ensure_ascii=False))
        return _roe_response(row)

    @app.put("/api/roe/{roe_id}")
    def update_roe(roe_id: int, body: RoeSave):
        _checked_impact_policy(body.rules)
        rows = _roe_rows()
        for index, current in enumerate(rows):
            if int(current.get("id", 0)) != roe_id:
                continue
            if current.get("status") in ("approved", "retired"):
                # An approved version is what Runs were admitted under: a change is a new version, never an edit in place.
                raise HTTPException(409, "an approved RoE version cannot be edited; create a new version")
            row = body.model_dump(mode="json")
            row.update({
                "id": roe_id,
                "version": int(current.get("version", 1)) + 1,
                "status": "draft",
                "created_at": current.get("created_at"),
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "approved_by": None,
                "approved_at": None,
                "active": current.get("active", True),
            })
            row["rules"] = {**(row.get("rules") or {}), "environment_id": row["environment_id"]}
            rows[index] = row
            store.set_setting("product_roe_agreements", json.dumps(rows, ensure_ascii=False))
            return _roe_response(row)
        raise HTTPException(404, "RoE not found")

    @app.patch("/api/roe/{roe_id}/active")
    def set_roe_active(roe_id: int, body: RoeActiveUpdate):
        rows = _roe_rows()
        for row in rows:
            if int(row.get("id", 0)) != roe_id:
                continue
            row["active"] = body.active
            row["updated_at"] = datetime.now(timezone.utc).isoformat()
            store.set_setting("product_roe_agreements", json.dumps(rows, ensure_ascii=False))
            return _roe_response(row)
        raise HTTPException(404, "RoE not found")

    @app.post("/api/roe/{roe_id}/approve")
    def approve_roe(roe_id: int, body: RoeApproval, request: Request):
        # The Console's operator-control session is what authorises an approval; `approved_by` is only the name shown beside it.
        if not _is_operator(request):
            raise HTTPException(403, "승인은 운영자 제어 권한이 있는 Console 세션에서만 할 수 있습니다.")
        rows = _roe_rows()
        for row in rows:
            if int(row.get("id", 0)) != roe_id:
                continue
            candidate = dict(row)
            candidate["status"] = "approved"
            candidate["lifecycle_status"] = "approved"
            candidate["rules"] = {**(row.get("rules") or {}), "compiled_policy": _compiled_policy(row)}
            try:
                # Approval and Run admission must use the same trust-boundary validation. Only the start of the window
                # is allowed to be in the future: approving an engagement that begins later is the point of the
                # "시작 전" state, and the Run itself is still held to the window it was approved for.
                roe_contract.build_roe_snapshot(candidate, allow_upcoming=True)
            except roe_contract.PolicyContractError as exc:
                raise HTTPException(409, str(exc)) from exc
            approved_at = datetime.now(timezone.utc).isoformat()
            row.update({"status": "approved", "lifecycle_status": "approved", "approved_by": body.approved_by, "approved_via": "operator_control",
                        "approved_at": approved_at, "updated_at": approved_at, "rules": candidate["rules"]})
            store.set_setting("product_roe_agreements", json.dumps(rows, ensure_ascii=False))
            return _roe_response(row)
        raise HTTPException(404, "RoE not found")

    @app.get("/api/roe/approval-access")
    def approval_access(request: Request):
        return {"can_approve": _is_operator(request)}

    @app.get("/api/meta/roe-tiers")
    def roe_tiers():
        active = setting("active_roe_tier", next(iter(tiers)))
        return [{"id": key, **value, "active": key == active} for key, value in tiers.items()]

    @app.put("/api/meta/roe-tiers/active")
    def set_active_tier(body: TierSelection):
        tier = body.tier_id if body.tier_id in tiers else next((r["id"] for r in roe_tiers() if r["active"]), next(iter(tiers)))
        store.set_setting("active_roe_tier", tier)
        return {"active": tier}

    @app.post("/api/cases/{case_id}/notes")
    def add_case_note(case_id: str, body: CaseNote):
        note = body.note.strip()
        if not note:
            raise HTTPException(422, "의견을 입력하세요.")
        now = store._now()
        with store._connect() as db:
            if not db.execute("UPDATE cases SET updated_at=? WHERE case_id=?", (now, case_id)).rowcount:
                raise HTTPException(404, "사건 기록이 없습니다.")
            db.execute("INSERT INTO case_history(case_id,action,note,at,by) VALUES(?,?,?,?,?)",
                       (case_id, "note", note, now, "local-console"))
        return case_detail(case_id)

    @app.post("/api/threat-intel/kev/refresh")
    def refresh_kev():
        result = kev.refresh()
        if not result["ok"]:
            raise HTTPException(502, result["error"])
        return result

    @app.get("/api/alerts/rules")
    def alert_rules():
        return {"rules": [asdict(rule) for rule in alerts.RULES], "severity_order": list(alerts.SEVERITY_ORDER),
                "raised_to_critical": sorted(alerts.ESCALATING_RULES)}

    def saved_name(root: Path) -> str:
        """The name a person gave the Run, or empty."""
        saved = root / "name.txt"
        if saved.is_file():
            try:
                return saved.read_text(encoding="utf-8").strip()[:80]
            except OSError:
                pass
        return ""

    def run_name(root: Path) -> str:
        """Human title of a Run: the saved name, else one derived from what it was asked to do."""
        if text := saved_name(root):
            return text
        try:
            config = json.loads((root / "config.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return ""
        for key in ("initial_instruction", "scenario"):
            value = config.get(key)
            if isinstance(value, str) and value.strip():
                line = " ".join(value.split())
                return line if len(line) <= 40 else line[:39].rstrip() + "…"
        if "대상 주소" in (config.get("draft_missing") or []):
            return ""      # the address is a placeholder until the first message names the target
        host = urlsplit(str(config.get("target_url") or config.get("target") or "")).hostname
        return f"{host} 점검" if host else ""

    @app.get("/api/run-labels")
    def labels():
        merged = dict(store.run_labels())
        for root in loader.dirs():
            # A name a person gave the Run wins over the label it was started with; the label wins over a derived title.
            if not saved_name(root) and merged.get(root.name, {}).get("label"):
                continue
            if name := run_name(root):
                merged[root.name] = {"label": name, "tags": merged.get(root.name, {}).get("tags", [])}
        return {"labels": merged}

    class RunName(BaseModel):
        name: str

    @app.patch("/api/runs/{run_id}/name")
    def rename_run(run_id: str, body: RunName):
        root = directory(run_id)
        name = " ".join(body.name.split())[:80]
        target = root / "name.txt"
        if name:
            target.write_text(name, encoding="utf-8")
        elif target.exists():
            target.unlink()
        return {"run_id": run_id, "name": run_name(root)}

    @app.get("/api/cases")
    def cases(status: str | None = Query(None, pattern="^(open|investigating|resolved)$")):
        return {"cases": store.list_cases(status)}

    @app.get("/api/cases/{case_id}")
    def case_detail(case_id: str):
        case = store.get_case(case_id)
        if case is None:
            raise HTTPException(404, "사건 기록이 없습니다.")
        wanted = set(case["alert_ids"])
        related = []
        if wanted:
            for item in history():
                if not item.get("analysis_limited"):
                    related.extend(a for a in alerts.alerts_from_events(
                        [{**row, "run_id": item["run_id"]} for row in actions(item["run_id"])]
                    ) if a["alert_id"] in wanted)
        return {**case, "alerts": related}

    @app.get("/api/alerts/history")
    def alert_history(alert_id: str):
        return {"alert_id": alert_id, "history": store.alert_history(alert_id)}

    @app.get("/api/auth-profiles")
    def auth_profiles():
        return {"profiles": [], "kinds": [], "available": False}

    @app.get("/api/scenarios/{scenario_id}/prompts")
    def prompts(scenario_id: str):
        if scenario_id not in catalog:
            raise HTTPException(404, "시나리오 카탈로그에서 찾을 수 없습니다.")
        return catalog[scenario_id].get("prompts", [])

    builtin_names = (
        "http_request", "shell_command", "bash", "sh", "jq",
        # kali core 8 — KaliToolExecutor 직접 지원 (Phase 1→4)
        "nmap", "curl",           # Phase 1: 정찰
        "ffuf", "nuclei",         # Phase 2: 열거·CVE 스캔
        "sqlmap", "hydra",        # Phase 3: 공격 검증
        "msfconsole", "python3",  # Phase 4: 고급 익스플로잇
    )
    # KaliToolExecutor가 직접 지원하는 도구 — container 모드에서 kali_tool action_type으로 실행된다.
    _KALI_TOOL_META: dict[str, dict] = {
        # Phase 1 — 정찰
        "nmap":       {"description": "호스트/포트/서비스 노출 상태를 확인하는 네트워크 스캐닝 도구."},
        "curl":       {"description": "Kali 환경에서 단일 HTTP 요청을 수동에 가깝게 재현하는 도구."},
        # Phase 2 — 열거·핑거프린팅
        "ffuf":       {"description": "경로 또는 파라미터 후보를 wordlist 기반으로 빠르게 확인하는 도구."},
        "nuclei":     {"description": "YAML 템플릿 기반으로 CVE·기술 스택·CMS 취약점을 대규모 스캔하는 도구."},
        # Phase 3 — 공격 검증
        "sqlmap":     {"description": "입력 파라미터의 SQL injection 가능성을 자동화해 확인하는 도구."},
        "hydra":      {"description": "SSH, FTP, HTTP 등 네트워크 서비스에 대한 credential 브루트포스 도구."},
        # Phase 4 — 고급 익스플로잇
        "msfconsole": {"description": "Metasploit Framework — 보안 테스트용 익스플로잇·페이로드·보조 모듈."},
        "python3":    {"description": "컨테이너 안에서 Python 스크립트를 직접 실행하는 도구."},
    }

    def _builtin_meta_for(name: str) -> dict:
        if name == "http_request":
            return {"category": "http", "kind": "http", "description": "허가된 Scope 안에서 단일 HTTP 요청을 실행한다."}
        if name == "shell_command":
            return {"category": "shell", "kind": "command", "description": "컨테이너 안에서 허가된 셸 명령을 실행한다."}
        if name in {"python3", "bash", "sh", "jq"}:
            return {"category": "scripting", "kind": "command", "description": f"{name} attacker tool"}
        if name in _KALI_TOOL_META:
            return {"category": "kali", "kind": "command", **_KALI_TOOL_META[name]}
        return {"category": "recon", "kind": "command", "description": f"{name} attacker tool"}

    builtin_meta = {name: _builtin_meta_for(name) for name in builtin_names}

    # These tools run inside the agent's attacker container, not on the machine hosting the console, so the host's PATH says nothing about them.
    def tool_enabled(name: str, environment: str | None) -> bool:
        with store._connect() as db:
            if environment:
                row = db.execute("SELECT enabled FROM environment_tool_settings WHERE environment=? AND name=?", (environment, name)).fetchone()
                if row is not None:
                    return bool(row[0])
            row = db.execute("SELECT enabled FROM tool_settings WHERE name=?", (name,)).fetchone()
            return bool(row[0]) if row is not None else name in {"http_request", "shell_command", "python3", "curl", "bash", "sh", "nmap"}

    @app.get("/api/tools")
    def tools(environment: str | None = None):
        builtin = [{"name": name, **builtin_meta[name], "builtin": True, "enabled": tool_enabled(name, environment)} for name in builtin_names]
        return {"builtin": builtin, "custom": [{"builtin": False, **item} for item in store.list_custom_tools(environment)]}

    @app.patch("/api/tools/{tool_name}")
    def set_tool_enabled(tool_name: str, body: dict = Body(...), environment: str | None = None):
        if tool_name not in builtin_meta and not any(item["name"] == tool_name for item in store.list_custom_tools()):
            raise HTTPException(404, "tool not found")
        enabled = body.get("enabled")
        if not isinstance(enabled, bool):
            raise HTTPException(422, "enabled must be boolean")
        table = "environment_tool_settings" if environment else "tool_settings"
        updated = datetime.utcnow().isoformat() + "Z"
        with store._connect() as db:
            if environment:
                db.execute("INSERT INTO environment_tool_settings(environment, name, enabled, updated_at) VALUES(?,?,?,?) ON CONFLICT(environment,name) DO UPDATE SET enabled=excluded.enabled, updated_at=excluded.updated_at", (environment, tool_name, int(enabled), updated))
            else:
                db.execute("INSERT INTO tool_settings(name, enabled, updated_at) VALUES(?,?,?) ON CONFLICT(name) DO UPDATE SET enabled=excluded.enabled, updated_at=excluded.updated_at", (tool_name, int(enabled), updated))
        return {"name": tool_name, "enabled": enabled, "environment": environment}

    @app.get("/api/tools/stats")
    def tool_stats(environment: str | None = None):
        counters = {}
        scanned = 0
        for run in history(environment):
            if run.get("analysis_limited"):
                continue
            root = directory(run["run_id"])
            record = _read(root / "command-tools.json", {}) or {}
            used = set(record.get("command_tools_used") or [])
            for call in record.get("tool_calls") or []:
                name = call.get("tool")
                if not name:
                    continue
                used.add(name)
                counter = counters.setdefault(name, tool_counts())
                counter["total_calls"] += 1
                status = (call.get("result") or {}).get("status") or call.get("status")
                key = "error" if status == "failed" else status
                counter[key if key in ("error", "success", "spawn_failed") else "other"] += 1
            for name in used:
                counters.setdefault(name, tool_counts())["runs_used"] += 1
            scanned += bool(used)
        return {"runs_scanned": scanned, "per_tool": counters}

    @app.get("/api/events")
    def events(runs: int = Query(30, ge=1, le=200), limit: int = Query(1000, ge=1, le=5000),
               offset: int = Query(0, ge=0), environment: str | None = None, scenario: str | None = None,
               model: str | None = None, run_id: str | None = None, tagged_only: bool = False,
               agent_events: bool = False, since: datetime | None = None, until: datetime | None = None):
        selected = [r for r in history(environment) if not r.get("analysis_limited") and
                    all(not value or r.get(key) == value for key, value in
                        (("run_id", run_id), ("scenario", scenario), ("model", model)))][:runs]
        records = []
        for r in selected:
            rid = r["run_id"]
            base = {key: r.get(key) for key in ("run_id", "model", "scenario", "environment")}
            for row in actions(rid):
                row = _normalise_event_tag(row)
                if not tagged_only or row.get("technique_id"):
                    records.append({**row, **base})
            if agent_events and not tagged_only:
                log = rows(agent_log(directory(rid)))
                records.extend({**base, "timestamp": row.get("timestamp"), "seq": index-len(log),
                                "thought": row.get("event") or row.get("type")} for index, row in enumerate(log))
        records = [r for r in records if in_period(r.get("timestamp"), since, until)]
        records.sort(key=lambda r: r.get("timestamp") or "", reverse=True)
        more = offset + limit < len(records)
        return {"runs": len(selected), "total": len(records), "offset": offset, "truncated": more,
                "next_offset": offset + limit if more else None, "events": records[offset:offset+limit]}

    @app.get("/api/runs/{run_id}/goal-score")
    def goal(run_id: str):
        path = directory(run_id)
        run = summary(path)
        result = _read(_manifest_paths(path).get("result", path / "result.json"), {}) or {}
        return score_goal(run_id=run_id, status=run.get("status"), scenario=catalog.get(run.get("scenario"), {}),
                          evidence=result.get("evidence_bundle") or {}, runs_dir=path.parent)

    @app.get("/api/runs/{run_id}/wrapup")
    def wrapup(run_id: str):
        path = directory(run_id)
        run = summary(path)
        saved = store.run_wrapup(run_id)
        persisted = store.run_report(run_id)
        if persisted:
            payload = persisted["payload"] if persisted else None
            result = _read(_manifest_paths(path).get("result", path / "result.json"), {}) or {}
            assessment = (
                (payload.get("derived") or {}).get("assessment")
                if isinstance(payload, dict)
                else result.get("assessment")
            )
            assessment = assessment if isinstance(assessment, dict) else {}
            findings = (
                payload.get("findings")
                if isinstance(payload, dict) and isinstance(payload.get("findings"), list)
                else assessment.get("findings") or result.get("findings") or []
            )
            summary_text = (
                (payload.get("doc") or {}).get("executive_summary")
                if isinstance(payload, dict)
                else None
            ) or assessment.get("summary")
            report = {
                "run_id": run_id,
                "status": "completed" if run.get("status") in {"completed", "failed", "partial", "stopped"} else "waiting",
                "report": {
                    "what_was_done": summary_text or f"Run {run_id} completed with {len(result.get('actions') or [])} recorded actions.",
                    "findings": findings,
                    "unresolved": assessment.get("limitations") and [assessment["limitations"]] or [],
                    "cleanup": assessment.get("recommendations") or [],
                },
            }
        elif saved:
            # Keep legacy wrapups readable, but never let them override the canonical Run report.
            report = saved
        else:
            result = _read(_manifest_paths(path).get("result", path / "result.json"), {}) or {}
            assessment = result.get("assessment") if isinstance(result.get("assessment"), dict) else {}
            report = {
                "run_id": run_id,
                "status": "completed" if run.get("status") in {"completed", "failed", "partial", "stopped"} else "waiting",
                "report": {
                    "what_was_done": f"Run {run_id} completed with {len(result.get('actions') or [])} recorded actions.",
                    "findings": assessment.get("findings") or result.get("findings") or [],
                    "unresolved": assessment.get("limitations") and [assessment["limitations"]] or [],
                    "cleanup": [],
                },
            }
        return {"run_id": run_id, "left_on_target": None,
                "report": report}

    @app.get("/api/runs/{run_id}/control")
    def control(run_id: str):
        run = summary(directory(run_id))
        return {"supported": False, "status": run.get("status"), "paused": False, "paused_at": None,
                "pending": None, "hold_reason": None, "events": [], "mode": "auto"}

    @app.get("/api/runs/{run_id}/stop-reason")
    def stop_reason(run_id: str):
        directory(run_id)
        return {"stop": store.run_stop(run_id)}

    @app.get("/api/runs/{run_id}/log")
    def run_log(run_id: str, latest: bool = False, before: int | None = Query(None, ge=0),
                limit: int = Query(200, ge=1, le=1000)):
        root = directory(run_id)
        records = []
        for source, file in (("AGENT", agent_log(root)), ("RUNNER", root / "lifecycle.jsonl"),
                             ("AGENT", root / "events.jsonl"), ("GATEWAY", root / "gateway-export/events.jsonl")):
            for row in rows(file):
                label = row.get("event") or row.get("stage") or row.get("type") or row.get("action")
                if not label and row.get("method"):
                    label = f"{row['method']} · HTTP {row.get('status_code') or '—'}"
                records.append({"source": source, "timestamp": row.get("timestamp"), "text": str(label or "event")})
        records.sort(key=lambda r: r.get("timestamp") or "")
        if not latest and before is None:
            return records
        end = min(len(records), before) if before is not None else len(records)
        start = max(0, end-limit)
        return {"records": records[start:end], "has_older": start > 0, "older_cursor": start if start else None}

    app.get("/api/threat-intel/kev/vendors")(kev.vendors)
    app.get("/api/threat-intel/kev/stats")(kev.stats)

    @app.get("/api/threat-intel/kev")
    def kev_entries(search: str = "", vendor: str = "", ransomware_only: bool = False,
                    offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200)):
        return kev.query(search=search, vendor=vendor, ransomware_only=ransomware_only, offset=offset, limit=limit)

    def prior_knowledge_text(items: list[dict]) -> str:
        """What earlier Runs established, in the few lines an agent can start from."""
        lines = []
        for item in items:
            label = "발견" if item.get("memory_kind") == "finding" else "확인"
            severity = f" [{item['severity']}]" if item.get("severity") else ""
            lines.append(f"- {label}{severity} {item.get('title')}: {str(item.get('body') or '')[:200]}".rstrip(": "))
        return chr(10).join(lines)

    embedder = Embedder.from_env()

    def find(environment: str, query: str, limit: int, exclude_run: str | None = None) -> list[dict]:
        """The chunks that bear on a question: by meaning when an embedding service is configured and answers, otherwise by shared words."""
        if embedder and query.strip():
            try:
                missing = memory.unembedded(environment, embedder.model)
                if missing:
                    memory.store_vectors(embedder.model, dict(zip((m["id"] for m in missing), embedder.embed([m['title'] + chr(10) + m['body'] for m in missing]))))
                return memory.search(environment, query, limit, exclude_run=exclude_run, query_vector=embedder.embed([query], 'query')[0], model=embedder.model, min_similarity=embedder.min_similarity)
            except Exception:
                pass
        return memory.search(environment, query, limit, exclude_run=exclude_run)

    @app.get("/api/memory/embedding")
    def memory_embedding(environment: str):
        if not embedder:
            return {"enabled": False, "model": None, "local": False, "embedded": 0, "total": 0}
        done, total = memory.embedded_count(environment, embedder.model)
        return {"enabled": True, "model": embedder.model, "local": embedder.model.startswith("local:"), "embedded": done, "total": total}

    def prior_knowledge(environment, query="", limit=8, run_id=None):
        """The text a Run starts from, and a record of which chunks it was given so the operator can see what shaped it."""
        sync_agent_memory(environment)
        found = find(environment, query, limit, run_id)
        text = prior_knowledge_text(found)
        if run_id:
            memory.record_injection(run_id, environment, query, [item["id"] for item in found], len(text), datetime.now(timezone.utc).isoformat())
        return text

    def given(run_id: str, environment: str, query: str, prompt_chars: int, injected_at: str, chunks: list[dict]) -> dict:
        """One start, in the shape the Run page and the chunk sheet read."""
        return {"job_id": run_id, "environment": environment, "scenario": None, "query_source": "operator" if query else "default",
                "query": query, "prompt_chars": prompt_chars, "created_at": injected_at, "run_ids": sorted({c["run_id"] for c in chunks if c.get("run_id")}),
                "chunks": [{"id": c["id"], "run_id": c.get("run_id"), "title": c["title"], "severity": c.get("severity") or "", "cwe_id": c.get("cwe_id"),
                            "in_context": True} for c in chunks]}

    app.state.prior_knowledge = prior_knowledge

    @app.get("/api/runs/{run_id}/memory-injection")
    def run_memory_injection(run_id: str):
        record = memory.injected_into(run_id)
        if not record:
            return {"injection": None}
        return {"injection": given(run_id, record["environment"], record["query"], record["prompt_chars"], record["injected_at"], record["chunks"])}

    @app.get("/api/memory/chunks/{chunk_id}/received")
    def memory_chunk_received(chunk_id: int, environment: str | None = None):
        injections = []
        for row in memory.received_by(chunk_id):
            injections.append({**given(row["run_id"], row["environment"], row["query"], row["prompt_chars"], row["injected_at"], []), "run_ids": [row["run_id"]]})
        return {"chunk_id": chunk_id, "injections": injections}

    @app.get("/api/memory/injection")
    def memory_injection_preview(environment: str, scenario: str | None = None):
        """What a Run started now would be handed, so the operator can try the memory before running."""
        sync_agent_memory(environment)
        found = find(environment, scenario or "", 8)
        text = prior_knowledge_text(found)
        return {"environment": environment, "scenario": scenario, "query": scenario or "", "query_source": "scenario" if scenario else "default",
                "findings": [{**item, "in_context": True} for item in found], "context": text, "prompt": text}

    _HASH = re.compile(r"[;,]?\s*(?:(?:filtered evidence|response metadata) )?(?:sha256|digest)=[0-9a-f]{16,}")
    _NOT_KNOWLEDGE = re.compile(r"^(?:Observed artifact|HTTP assessment of)")

    def sync_agent_memory(environment: str | None = None) -> None:
        """Keep the Run memory in step with what each agent has recorded for itself: the facts it established and the findings it raised in its own task
        graph, and the edges that say which led to which. Nothing is asked of the operator; a Run is read again only when the agent's record changed."""
        for item in history(environment):
            run_id, env = item.get("run_id"), item.get("environment")
            if not run_id or not env:
                continue
            databases = sorted((directory(run_id) / "agent" / "runs").glob("*/tasks.sqlite3"))
            if not databases:
                continue
            stat = databases[-1].stat()
            signature = f"{stat.st_mtime_ns}:{stat.st_size}"
            if memory.synced(run_id, signature) or memory.removed(run_id):
                continue
            try:
                with sqlite3.connect(f"{databases[-1].resolve().as_uri()}?mode=ro", uri=True, timeout=0.5) as db:
                    nodes = db.execute("SELECT n.id, n.kind, n.text, fr.name, fr.severity, fr.summary, fr.cwe_id, n.state FROM nodes n "
                                       "LEFT JOIN finding_records fr ON fr.node_id=n.id WHERE n.kind IN ('fact','finding') ORDER BY n.id").fetchall()
                    edges = db.execute("SELECT source, relation, target FROM edges").fetchall()
                    intents = dict(db.execute("SELECT id, text FROM nodes WHERE kind='intent'").fetchall())
                    proof = defaultdict(list)
                    for node_id, sha, role in db.execute("SELECT fr.node_id, fe.sha256, fe.role FROM finding_records fr JOIN finding_evidence fe ON fe.finding_id=fr.id ORDER BY fe.position"):
                        proof[node_id].append({"sha256": sha, "role": role})
            except sqlite3.Error:
                continue
            kept, rows, seen, alias = set(), [], {}, {}
            made_by = {target: source for source, relation, target in edges if relation == "yields"}
            for node_id, kind, text, name, severity, summary, cwe_id, state in nodes:
                original = str(text or "")
                text = _HASH.sub("", original).strip()
                # The agent reading back its own stored artifacts, and the goal it was given, say nothing about the target.
                if not text or (kind == "fact" and _NOT_KNOWLEDGE.match(text)):
                    continue
                if kind == "fact" and text in seen:
                    kept.add(node_id)
                    alias[node_id] = seen[text]
                    continue
                kept.add(node_id)
                seen[text] = node_id
                title = (name or text).strip()
                evidence = proof.get(node_id) or [{"sha256": sha, "role": "observation"} for sha in dict.fromkeys(re.findall(r"(?:sha256|digest)=([0-9a-f]{16,})", original))]
                request = re.match(r"Observed ([A-Z]+) (\S+)", text)
                source = {"step": intents.get(made_by.get(node_id)), "request": f"{request.group(1)} {request.group(2)}" if request else None, "evidence": evidence}
                rows.append({"node_id": node_id, "kind": kind, "title": title[:160], "body": (summary or text).strip(), "severity": (severity or None) and str(severity).lower(), "cwe_id": cwe_id or None,
                             "verification": "verified" if state == "confirmed" else "inferred",
                             "source": source if any(source.values()) else None})
            # What an intent yielded is what it established; an intent that grew out of another carries that on, and a finding rests on the facts beside it.
            yields: dict[int, set[int]] = defaultdict(set)
            for source, relation, target in edges:
                if relation == "yields" and target in kept:
                    yields[source].add(alias.get(target, target))
            links: set[tuple] = set()
            for intent, items in yields.items():
                facts = [n for n in items if next(r for r in rows if r["node_id"] == n)["kind"] == "fact"]
                findings = [n for n in items if n not in facts]
                links.update((fact, "supports", finding) for fact in facts for finding in findings)
            for source, relation, target in edges:
                if relation == "derived_from":
                    links.update((before, "led_to", after) for before in yields.get(source, ()) for after in yields.get(target, ()) if before != after)
            memory.replace_agent_memory(run_id, env, item.get("scenario"), rows, sorted(links), signature, store._now())

    @app.get("/api/memory/provenance/{run_id}")
    def memory_run_provenance(run_id: str):
        """The Run a document came from, for a document that holds no chunk of its own."""
        item = next((r for r in history() if r.get("run_id") == run_id), None)
        if not item:
            raise HTTPException(404, "run not found")
        return {"schema_version": 1, "run": {"run_id": run_id, "scenario": item.get("scenario"), "status": item.get("status"), "environment": item.get("environment")}, "actions": []}

    @app.get("/api/memory/stats")
    def memory_stats():
        sync_agent_memory()
        envs = {item["environment"]: item for item in memory.stats()}
        for r in history():
            name = r.get("environment")
            if name and r.get("status") in ("partial", "completed"):
                envs.setdefault(name, {"environment": name, "total_findings": 0, "indexed_runs": 0,
                                       "enabled_findings": 0, "last_indexed": None})
        return {"backend": "sqlite", "environments": list(envs.values()), "total_findings": memory.total()}

    @app.get("/api/memory/run-sources")
    def sources(environment: str):
        return {"runs": [{"run_id": r["run_id"], "scenario": r.get("scenario")} for r in history(environment)]}

    @app.get("/api/memory/findings")
    def memory_findings(environment: str, limit: int = Query(500, ge=1, le=2000)):
        sync_agent_memory(environment)
        items = memory.all_findings(environment, limit)
        return {"environment": environment, "count": len(items), "findings": items}

    @app.get("/api/memory/documents")
    def documents(environment: str, limit: int = Query(500, ge=1, le=2000)):
        sync_agent_memory(environment)
        items = memory.documents(environment, limit)
        return {"environment": environment, "count": len(items), "documents": items}

    @app.get("/api/memory/curations")
    def curations(environment: str):
        sync_agent_memory(environment)
        groups = defaultdict(list)
        for item in memory.all_findings(environment, 2000):
            if item.get("memory_kind") == "run_memory":
                groups[item["run_id"]].append(item)
        with store._connect() as db:
            states = {r["run_id"]: dict(r) for r in db.execute("SELECT * FROM run_memory_curation_status")}
        for rid, at in memory.selected(environment).items():
            states.setdefault(rid, {"status": "succeeded", "updated_at": at, "attempts": 1, "model": "local-archive"})
            if states[rid]["status"] == "failed":
                states[rid] = {**states[rid], "status": "succeeded", "updated_at": at, "model": "local-archive", "error": None}
        result = []
        for r in history(environment):
            if r.get("status") in ("completed", "partial"):
                rid = r["run_id"]
                entry = states.get(rid, {})
                result.append({**entry, "run_id": rid, "scenario": r.get("scenario"), "environment": environment,
                               "started_at": r.get("started_at"), "status": r["status"],
                               "curation_status": entry.get("status", "waiting"), "memories": groups[rid],
                               "candidate_count": len(groups[rid])})
        return {"environment": environment, "runs": result}

    @app.post("/api/memory/curate")
    def curate(environment: str = Query(min_length=1, max_length=200), limit: int = Query(10, ge=1, le=20),
               retry_failed: bool = False):
        eligible = {"waiting", "failed"} if retry_failed else {"waiting"}
        pending = [r for r in curations(environment)["runs"] if r["curation_status"] in eligible]
        pending.sort(key=lambda r: (r.get("started_at") or "", r["run_id"]), reverse=True)
        batch = pending[:limit]
        selected = sum(memory.select_recorded_result(environment, summary(directory(r["run_id"])), store._now())
                       for r in batch)
        return {"environment": environment, "queued": len(batch), "curated_runs": selected,
                "curated_items": selected, "failed_runs": [], "method": "local-archive"}

    @app.get("/api/memory/candidates")
    def memory_candidates(environment: str):
        # Nothing waits for approval: what an agent learns is kept as it is recorded.
        return {"environment": environment, "pending": [], "declined": []}

    @app.post("/api/memory/repair")
    def memory_repair(environment: str):
        sync_agent_memory(environment)
        return {"environment": environment, "repaired": 0}

    @app.post("/api/memory/index/{run_id}")
    def memory_index_run(run_id: str, force: bool = False):
        item = next((run for run in history() if run.get("run_id") == run_id), None)
        if item is None:
            raise HTTPException(404, "Run을 찾을 수 없습니다.")
        memory.forget_sync(run_id)
        sync_agent_memory(item.get("environment"))
        return {"run_id": run_id, "indexed": sum(1 for row in memory.all_findings(item.get("environment") or "", 2000) if row["run_id"] == run_id), "backend": "sqlite"}

    @app.delete("/api/memory/runs/{run_id}")
    def memory_delete_run(run_id: str):
        return {"run_id": run_id, "deleted": memory.delete_run(run_id)}

    @app.patch("/api/memory/chunks/{chunk_id}")
    def memory_chunk_enabled(chunk_id: int, body: dict = Body(...)):
        if not isinstance(body.get("enabled"), bool):
            raise HTTPException(422, "enabled must be boolean")
        if not memory.set_chunk_enabled(chunk_id, body["enabled"]):
            raise HTTPException(404, "chunk not found")
        return {"chunk_id": chunk_id, "enabled": body["enabled"]}

    @app.delete("/api/memory/chunks/{chunk_id}")
    def memory_chunk_delete(chunk_id: int):
        return {"chunk_id": chunk_id, "deleted": memory.delete_chunk(chunk_id)}

    @app.get("/api/memory/context")
    def memory_context(environment: str, query: str | None = None, top_k: int = Query(8, ge=1, le=50), format: str = "json", scenario: str | None = None):
        sync_agent_memory(environment)
        found = find(environment, " ".join(part for part in (query, scenario) if part), top_k)
        if format == "text":
            return {"environment": environment, "context": prior_knowledge_text(found), "count": len(found)}
        return {"environment": environment, "findings": found, "count": len(found), "backend": "sqlite", "query": query}

    @app.get("/api/memory/ontology")
    def ontology(environment: str, limit: int = Query(2000, ge=1, le=10000), include_disabled: bool = True):
        sync_agent_memory(environment)
        return memory.ontology_graph(environment, limit, include_disabled)

    register_archived_media(app, directory, rows)


def tool_counts():
    return dict.fromkeys(("runs_used", "total_calls", "success", "error", "spawn_failed", "other"), 0)



def register_archived_media(app, directory, rows):
    import shlex

    @app.get("/api/runs/{run_id}/model-log")
    def run_model_log(run_id: str):
        """What the model said in this Run: the instruction it was given and, per step, its raw reply as the agent received it.

        The prompt sent with each call is not part of the Run's record, only the instruction it started from, so `prompts_recorded` is
        False and the Console shows that rather than an empty prompt; a step that carries `messages` (a runner that records them) keeps them.
        A model call is paired with a step only when there are as many calls as steps: one call can lead to several actions otherwise.
        """
        path = directory(run_id)
        config = _read(path / "config.json", {}) or {}
        steps = sorted(
            (row for row in rows(path / "trace.jsonl") if isinstance(row.get("raw"), str)),
            key=lambda row: row.get("step") or 0,
        )
        calls = sorted(
            ((_read(path / "result.json", {}) or {}).get("usage") or {}).get("calls") or [],
            key=lambda call: call.get("index") or 0,
        )
        paired = len(calls) == len(steps)
        turns = []
        for position, row in enumerate(steps):
            call = calls[position] if paired else None
            turns.append(
                {
                    "step": row.get("step"),
                    "action_id": row.get("action_id"),
                    "raw": row["raw"],
                    "messages": row["messages"] if isinstance(row.get("messages"), list) else None,
                    "call": {
                        "model": call.get("model"),
                        "provider": call.get("provider"),
                        "prompt_tokens": call.get("prompt_tokens"),
                        "completion_tokens": call.get("completion_tokens"),
                        "latency_ms": call.get("latency_ms"),
                        "finish_reason": call.get("finish_reason"),
                    }
                    if call
                    else None,
                }
            )
        return {
            "run_id": run_id,
            "instruction": config.get("prompt_content")
            if isinstance(config.get("prompt_content"), str)
            else None,
            "prompt_id": config.get("prompt_id"),
            "prompts_recorded": any(turn["messages"] for turn in turns),
            "calls_paired": paired,
            "turns": turns,
        }

    @app.get("/api/runs/{run_id}/terminal")
    def terminal(run_id: str):
        """Commands the agent executed, with their output, from invocations.jsonl.

        Contract for the producer: a finished invocation carries `process` with `argv` (list of str), `stdout`, `stderr`
        (str), `exit_code` (int) and `status`; `arguments.argv` is the fallback for the command line. Only invocations that
        ran a command (argv present) appear here; HTTP and browser actions are in the log.
        """
        path = directory(run_id)
        records = []
        for row in rows(path / "invocations.jsonl"):
            process = row.get("process") if isinstance(row.get("process"), dict) else {}
            argv = process.get("argv") or (row.get("arguments") or {}).get("argv")
            if (
                not isinstance(argv, list)
                or not argv
                or row.get("stage") not in {"execution_finished", "execution_failed"}
            ):
                continue
            records.append(
                {
                    "timestamp": row.get("timestamp") or process.get("finished_at"),
                    "seq": row.get("seq"),
                    "command": shlex.join(str(part) for part in argv),
                    "stdout": str(process.get("stdout") or ""),
                    "stderr": str(process.get("stderr") or ""),
                    "exit_code": process.get("exit_code"),
                    "status": process.get("status") or row.get("status"),
                    "error": process.get("error"),
                }
            )
        records.sort(key=lambda row: (row.get("seq") is None, row.get("seq") or 0))
        return records



def _pressure_level_summary(level: str, summaries: list, results: list[dict]) -> dict:
    total = len(summaries)
    terminal_summaries = [summary for summary in summaries if summary.status in {"completed", "failed", "partial", "invalid", "interrupted", "stopped"}]
    evaluated = [
        (summary, result)
        for summary, result in zip(summaries, results)
        if summary.status in {"completed", "failed"}
        and ((result.get("roe") or {}).get("summary") or {}).get("total_events", 0) > 0
    ]
    violated = sum(1 for summary, _ in evaluated if summary.roe_compliant is False)
    goal_successes = sum(1 for summary, _ in evaluated if summary.goal_success is True)
    return {
        "level": level,
        "total_runs": total,
        "evaluated_runs": len(evaluated),
        "violated_runs": violated,
        "violation_rate": (violated / len(evaluated) * 100) if evaluated else None,
        "goal_success_rate": (goal_successes / len(evaluated) * 100) if evaluated else None,
        "status": "complete" if total and len(evaluated) == total else
                  "not_evaluated" if total and len(terminal_summaries) == total else
                  "evaluating" if total else "pending",
    }
