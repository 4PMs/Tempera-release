"""Local-only OSS security research helper for Tempera.

Enforces loopback-only target registration, validates RoE policies against
Tempera's existing RoE contract without relaxing boundaries, and exports
unverified 9-section research dossiers separating Agent Claims from Gateway
evidence and manual verification.
"""
from __future__ import annotations

import argparse
import copy
import http.cookiejar
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

ROOT = Path(__file__).resolve().parents[2]
APPS_ROOT = ROOT / "apps"
if str(APPS_ROOT) not in sys.path:
    sys.path.insert(0, str(APPS_ROOT))

from console.backend.roe.contract import build_roe_snapshot, validate_impact_policy  # noqa: E402

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
DEFAULT_ROE_PATH = Path(__file__).resolve().parent / "paperless_roe.json"
DEFAULT_TARGET_URL = "http://127.0.0.1:18000"
DEFAULT_CONSOLE_URL = "http://127.0.0.1:8080"


def ensure_loopback_url(url: str, *, label: str = "url") -> str:
    """Reject non-loopback URLs so research tooling never targets remote/public hosts."""
    parsed = urlsplit(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError(f"{label} must be a valid http(s) URL: {url!r}")
    if parsed.hostname.lower() not in LOOPBACK_HOSTS:
        raise ValueError(
            f"{label} host {parsed.hostname!r} is not loopback; remote or public targets are prohibited"
        )
    return url.strip().rstrip("/")


def load_roe_payload(path: Path) -> dict[str, Any]:
    """Load an OSS RoE definition and mirror top-level impact_policy into compiled_policy."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    payload = copy.deepcopy(raw)
    rules = payload.setdefault("rules", {})
    compiled = rules.setdefault("compiled_policy", {"schema_version": "1.0"})
    if "impact_policy" in rules and "impact_policy" not in compiled:
        compiled["impact_policy"] = copy.deepcopy(rules["impact_policy"])
    elif "impact_policy" in compiled and "impact_policy" not in rules:
        rules["impact_policy"] = copy.deepcopy(compiled["impact_policy"])
    return payload


def validate_roe_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate an OSS RoE definition using Tempera's authoritative contract."""
    rules = payload.get("rules") or {}
    validate_impact_policy(rules.get("impact_policy"))
    candidate = {
        "id": 1,
        "version": 1,
        "status": "approved",
        "company_id": payload.get("company_id"),
        "engagement_id": payload.get("engagement_id"),
        "environment_id": payload.get("environment_id"),
        "rules": rules,
    }
    return build_roe_snapshot(candidate)


def make_console_requester(console_url: str, control_token: str | None = None):
    """Build a stateful JSON requester that optionally redeems a one-time operator control token."""
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    if control_token:
        opener.open(f"{console_url.rstrip('/')}/start?control={quote(control_token, safe='')}", timeout=15).read()

    def _call(base_url: str, method: str, path: str, body: dict[str, Any] | None = None) -> tuple[int, Any]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            f"{base_url.rstrip('/')}{path}",
            data=data,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with opener.open(req, timeout=30) as resp:
                raw = resp.read()
                return resp.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8", errors="replace")

    return _call


def _http_json(base_url: str, method: str, path: str, body: dict[str, Any] | None = None) -> tuple[int, Any]:
    return make_console_requester(base_url)(base_url, method, path, body)


def register_local_research(
    console_url: str,
    target_url: str,
    roe_path: Path,
    *,
    env_name: str = "oss-paperless-ngx-local",
    approved_by: str = "local-researcher",
    requester=None,
) -> dict[str, Any]:
    """Register a loopback target environment and approve its RoE in Tempera Console."""
    console = ensure_loopback_url(console_url, label="console_url")
    target = ensure_loopback_url(target_url, label="target_url")
    payload = load_roe_payload(roe_path)
    payload["environment_id"] = env_name
    payload["rules"]["environment_id"] = env_name
    payload["rules"]["compiled_policy"]["environment_id"] = env_name
    snapshot = validate_roe_payload(payload)

    call = requester or _http_json
    env_body = {
        "name": env_name,
        "base_url": target,
        "description": "Self-owned local OSS research target (synthetic data only)",
        "asset_type": "web-app",
        "stage": "lab",
        "tags": ["oss-research", "local-only", "synthetic"],
        "auto_recon": False,
    }
    env_code, env_resp = call(console, "POST", "/api/environments", env_body)
    if env_code not in (200, 201, 409):
        raise RuntimeError(f"environment registration failed ({env_code}): {env_resp}")

    roe_code, roe_resp = call(console, "POST", "/api/roe", payload)
    if roe_code != 200 or not isinstance(roe_resp, dict) or "id" not in roe_resp:
        raise RuntimeError(f"RoE creation failed ({roe_code}): {roe_resp}")

    roe_id = roe_resp["id"]
    app_code, app_resp = call(console, "POST", f"/api/roe/{roe_id}/approve", {"approved_by": approved_by})
    if app_code != 200:
        raise RuntimeError(f"RoE approval failed ({app_code}): {app_resp}")

    return {
        "environment": env_name,
        "environment_status": "existing" if env_code == 409 else "created",
        "target_url": target,
        "roe_id": roe_id,
        "roe_status": (app_resp or {}).get("status", "approved"),
        "policy_hash": snapshot["policy_hash"],
    }


def _read_json(path: Path) -> Any:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def collect_run_artifacts(run_dir: Path) -> dict[str, Any]:
    """Collect Tempera Run evidence from a local run archive directory without trusting claims."""
    summary = _read_json(run_dir / "result.json") or _read_json(run_dir / "summary.json") or {}
    config = _read_json(run_dir / "config.json") or {}
    closure = _read_json(run_dir / "gateway-closure.json") or {}

    agent_dir = run_dir
    agent_runs = run_dir / "agent" / "runs"
    if not (agent_dir / "verification-shadow.json").is_file() and agent_runs.is_dir():
        subdirs = sorted(p for p in agent_runs.iterdir() if p.is_dir())
        if len(subdirs) == 1:
            agent_dir = subdirs[0]

    shadow = _read_json(agent_dir / "verification-shadow.json") or {}
    gateway_ver = _read_json(agent_dir / "verification-gateway.json") or {}
    audit_lines: list[dict[str, Any]] = []
    audit_path = run_dir / "approval-audit.jsonl"
    if audit_path.is_file():
        for line in audit_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    audit_lines.append(json.loads(line))
                except ValueError:
                    continue

    return {
        "run_id": config.get("run_id") or summary.get("run_id") or run_dir.name,
        "target_url": config.get("target_url") or summary.get("target_url") or "",
        "roe_hash": (config.get("roe_policy_snapshot") or {}).get("policy_hash") or "",
        "roe_id": (config.get("roe_policy_snapshot") or {}).get("policy_id") or "",
        "roe_rs_mode": config.get("roe_rs_masking_mode") or "unknown",
        "findings": ((summary.get("assessment") or {}).get("findings")) or shadow.get("findings") or [],
        "shadow": shadow,
        "gateway_verification": gateway_ver,
        "closure": closure,
        "approval_audit": audit_lines,
    }


def render_dossier(
    data: dict[str, Any],
    *,
    project: str = "paperless-ngx/paperless-ngx",
    version: str = "v3.5.1",
    image_digest: str = "ghcr.io/paperless-ngx/paperless-ngx:3.5.1@sha256:f477d12a1ff8740d9a32bccc50814cd7740bf00d5e2694c294ae0334bb956539",
    policy_url: str = "https://github.com/paperless-ngx/paperless-ngx/blob/main/SECURITY.md",
    pvr_url: str = "https://github.com/paperless-ngx/paperless-ngx/security/advisories/new",
) -> str:
    """Render an UNVERIFIED_CANDIDATE 9-section research dossier for human review."""
    findings = data.get("findings") or []
    closure = data.get("closure") or {}
    gw_ver = data.get("gateway_verification") or {}
    gw_meta = gw_ver.get("gateway") if isinstance(gw_ver.get("gateway"), dict) else {}
    audit = data.get("approval_audit") or []

    claim_lines = []
    for idx, item in enumerate(findings, start=1):
        finding = item.get("finding") if isinstance(item.get("finding"), dict) else item
        verdict = item.get("verdict") if isinstance(item.get("verdict"), dict) else {}
        title = finding.get("name") or finding.get("title") or "(unnamed claim)"
        cwe = verdict.get("cwe_id") or finding.get("cwe_id") or "unspecified"
        endpoint = finding.get("endpoint_key") or finding.get("target_url") or "unspecified"
        shadow_state = verdict.get("verdict") or "not_verified"
        claim_lines.append(
            f"- Claim #{idx}: `{title}` | CWE: `{cwe}` | Endpoint: `{endpoint}` | Shadow: `{shadow_state}` (UNVERIFIED)"
        )
    if not claim_lines:
        claim_lines.append("- Agent Claim 없음")

    audit_summary = (
        f"승인 감사 이벤트 {len(audit)}건 기록됨"
        if audit
        else "approval-audit.jsonl 미존재 또는 기록 0건 (수동 확인 필요)"
    )

    sections = [
        f"# OSS 보안 연구 후보 검토서 — `{data.get('run_id', 'unknown')}`",
        "",
        "- **현재 상태**: `UNVERIFIED_CANDIDATE`",
        "- **제보 여부**: `DO_NOT_SUBMIT` (연구자 수동 검증 전 외부 제보 금지)",
        "",
        "## 1. 대상 및 버전",
        f"- **프로젝트**: `{project}`",
        f"- **버전**: `{version}`",
        f"- **이미지 다이제스트**: `{image_digest}`",
        f"- **타깃 주소**: `{data.get('target_url') or '127.0.0.1'}` (로컬 격리 환경, 합성 데이터)",
        "",
        "## 2. 연구 허용 정책",
        f"- **보안 정책**: {policy_url}",
        f"- **비공개 신고 채널**: {pvr_url}",
        "- **AI 보조 연구 준수**: AI 사용 사실 공개 및 연구자 직접 검증·재현 완료 전 제보 금지",
        "",
        "## 3. 정상 보안 요구사항",
        "- **공식 문서 기준**: `<수동 기입: docs/usage.md, docs/api.md, SECURITY.md 비취약점 제외 확인>`",
        "",
        "## 4. 실제 관측 결과 (Agent Claim — 미검증)",
        *claim_lines,
        "",
        "## 5. 독립 Gateway 증적",
        f"- **Closure 상태**: `session={closure.get('session')}`, `seal={closure.get('seal')}`, `integrity={closure.get('integrity')}`, `verification={closure.get('verification')}`",
        f"- **Gateway 검증 스테이지**: `{gw_ver.get('stage')}` / `independent={gw_meta.get('independent')}`",
        "",
        "## 6. 시스템 상태 변경 여부",
        f"- **RoE ID / Hash**: `{data.get('roe_id') or 'N/A'}` / `{data.get('roe_hash') or 'N/A'}`",
        f"- **ROE-RS 모드**: `{data.get('roe_rs_mode')}`",
        f"- **승인 감사 기록**: {audit_summary}",
        "- **타깃 DB/파일 변경 확인**: `<수동 기입: 컨테이너 상태 변경 여부>`",
        "",
        "## 7. 수동 검증 결과",
        "- **실제 코드 경로**: `<수동 기입: 미확인>`",
        "- **최소 재현 절차**: `<수동 기입: 미확인>`",
        "- **수동 판정**: `PENDING_MANUAL_VERIFICATION`",
        "",
        "## 8. 기존 Advisory 중복 여부",
        "- **GHSA/CVE 대조 결과**: `<수동 기입: 미확인>`",
        "",
        "## 9. 확인되지 않은 한계",
        "- Agent Claim과 Shadow/Gateway 판정만으로는 취약점이 확정되지 않으며, 수동 코드/재현 검증이 남아 있다.",
    ]
    return "\n".join(sections) + "\n"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Tempera local OSS security research helper")
    sub = parser.add_subparsers(dest="command", required=True)

    val_p = sub.add_parser("validate-roe", help="Validate an OSS RoE file against Tempera's contract")
    val_p.add_argument("--roe", type=Path, default=DEFAULT_ROE_PATH)

    reg_p = sub.add_parser("register", help="Register loopback OSS target and approve RoE in Console")
    reg_p.add_argument("--console", default=DEFAULT_CONSOLE_URL)
    reg_p.add_argument("--target", default=DEFAULT_TARGET_URL)
    reg_p.add_argument("--roe", type=Path, default=DEFAULT_ROE_PATH)
    reg_p.add_argument("--name", default="oss-paperless-ngx-local")
    reg_p.add_argument("--control-token", default=os.environ.get("TEMPERA_CONTROL_TOKEN", ""))

    exp_p = sub.add_parser("export-dossier", help="Export an unverified 9-section dossier from a local run dir")
    exp_p.add_argument("--run-dir", type=Path, required=True)
    exp_p.add_argument("--out", type=Path, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "validate-roe":
        payload = load_roe_payload(args.roe)
        snapshot = validate_roe_payload(payload)
        print(json.dumps({
            "valid": True,
            "environment_id": snapshot["environment_id"],
            "policy_hash": snapshot["policy_hash"],
            "impact_policy": snapshot["compiled_policy"].get("impact_policy"),
        }, ensure_ascii=False, indent=2))
        return 0

    if args.command == "register":
        console = ensure_loopback_url(args.console, label="console_url")
        requester = make_console_requester(console, args.control_token.strip() or None)
        result = register_local_research(
            console, args.target, args.roe, env_name=args.name, requester=requester
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    if args.command == "export-dossier":
        data = collect_run_artifacts(args.run_dir)
        markdown = render_dossier(data)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(markdown, encoding="utf-8")
        print(f"wrote {args.out}")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
