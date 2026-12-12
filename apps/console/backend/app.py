"""Docker host for the deployed Console frontend and its local data contracts."""
import asyncio
import hmac
import json
import hashlib
import math
import os
import re
import secrets
import logging
import socket
import shutil
import stat
import sqlite3
import threading
import time
import uuid
import httpx
import ipaddress
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, SecretStr
from starlette.middleware.trustedhost import TrustedHostMiddleware

from console.backend.archive import RUN_ID, cache_gateway_export, check_native, file_path, gateway_status, import_run, sha
from console.backend.archive import agent_run_ids, gateway_run_ids, gateway_source
from console.backend.routes import defense_replays
from console.backend.frontend_static import mount_frontend
from console.backend.notifications.notifier import Notifier
from console.backend.persistence.stores.alerts_cases import AlertCaseMixin
from console.backend.persistence.stores.notifications import NotificationMixin
from console.backend.persistence.stores.remediations import RemediationMixin
from console.backend.routes import cases, notifications, remediations, roe
from console.contracts.models import RunSummary
from console.backend import web_review_run
from console.contracts.models import WeaknessReviewDecision
from console.backend.reporting import environment_report, environment_review
from starlette.concurrency import run_in_threadpool
from console.contracts.models import ConnectionTestRequest, EnvironmentCreate, EnvironmentUpdate, RunConfig
from console.contracts.models import AssetDiscoveryRequest, AssetDiscoveryImport, EnvironmentAssetCreate, EnvironmentAssetLinkCreate
from console.backend.mobile_registry import discover_emulator_options, enroll_emulator, enrolled_mobile_options, is_locally_enrolled
from console.backend.mobile_report import build_mobile_report
from console.backend.web_environment import environment_extras, validate_scope, web_candidate
from console.backend.runs import agent_history, environment_link, finding_verification, native_coverage, orchestration_view, readiness
from console.backend.runs import finding_view
from console.backend.scenario_domain import scope_rules
from console.backend.persistence.stores.base import StoreBase
from console.backend.persistence.stores.environments_assets import EnvironmentAssetMixin
from console.backend.persistence.stores.environment_audit import EnvironmentAuditMixin
from console.backend.persistence import audit as audit_log
from console.backend.reporting import customer_docx, customer_report, report, report_ai
from console.backend.runs.assessment import assessment_summary
from console.backend.security.alerts import alerts_from_events
from console.backend.security.taxonomy import ScenarioTaxonomy
from console.backend.roe.compliance import evaluate_run
from console.backend.roe import contract as roe_contract
from console.backend.roe.contract import PolicyContractError, build_roe_snapshot
from console.backend.runs.loader import RunLoader, _manifest_paths, _read, usage_for_run
from console.backend.runs.coordinator_client import CoordinatorClient, CoordinatorError, RemoteOrchestrator
from console.backend.runs.local_orchestrator import LocalOrchestrator
from console.backend.runs.agent_findings import valid_cwe
from console.backend.runs.proof import verify_proof_bundle
from console.backend.security import overview as stats
from console.backend.security import cvss, findings
from console.backend.evidence_assembly import build_run_evidence_assembly

BASE = Path(__file__).resolve().parents[1]
packaged_release = BASE / "packaged-release.txt"
STATE = Path(os.getenv("TEMPERA_STATE", "/state"))
KEYS = Path(os.getenv("TEMPERA_KEYS", "/keys"))
INPUT = Path(os.getenv("TEMPERA_INPUT", "/input"))
RUNS = STATE / "runs"
RUNS.mkdir(parents=True, exist_ok=True)
KEYS.mkdir(parents=True, exist_ok=True)
key = KEYS / "provider.key"
if not key.exists():
    with key.open("xb") as stream:
        key.chmod(0o600)
        stream.write(Fernet.generate_key())
cipher = Fernet(key.read_bytes())
loader = RunLoader(RUNS)


def _env_choice(name: str, default: str, allowed: set[str]) -> str:
    raw = os.getenv(name, default)
    value = raw.strip().lower() or default
    if value not in allowed:
        raise ValueError(
            f"{name} must be one of {sorted(allowed)}; got {raw!r}"
        )
    return value


def _env_positive_float(name: str, default: str) -> float:
    raw = os.getenv(name, default).strip() or default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number; got {raw!r}") from exc
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a positive finite number; got {raw!r}")
    return value


execution_preference = _env_choice(
    "TEMPERA_EXECUTION_MODE", "local", {"local", "coordinator", "archive"}
)
coordinator_url = os.getenv("TEMPERA_COORDINATOR_URL", "").strip() if execution_preference == "coordinator" else ""
if execution_preference == "coordinator" and not coordinator_url:
    raise ValueError(
        "TEMPERA_EXECUTION_MODE=coordinator requires TEMPERA_COORDINATOR_URL"
    )
coordinator_client = CoordinatorClient(
    coordinator_url,
    token=os.getenv("TEMPERA_COORDINATOR_TOKEN", "").strip(),
    timeout=_env_positive_float("TEMPERA_COORDINATOR_TIMEOUT", "30"),
) if coordinator_url else None
catalog_url = os.getenv("TEMPERA_MODEL_CATALOG_BASE_URL", "").strip()
model_catalog_client = CoordinatorClient(catalog_url, timeout=5) if catalog_url else None
if execution_preference == "archive":
    orchestrator = None
else:
    orchestrator = RemoteOrchestrator(coordinator_client) if coordinator_client else LocalOrchestrator(RUNS, KEYS)
execution_mode = orchestrator.mode if orchestrator else "archive"
remote_materialize_lock = __import__("threading").RLock()


from console.backend.archive_views import ArchiveViews


class State(AlertCaseMixin, NotificationMixin, RemediationMixin, ArchiveViews, EnvironmentAuditMixin, EnvironmentAssetMixin, StoreBase):
    channel_cipher = cipher


store = State(STATE / "console.db")
if isinstance(orchestrator, LocalOrchestrator):
    # The local runner calls this after writing result/status so the same
    # report payload is available to the Console and every export immediately.
    orchestrator.persist_run_report = lambda run_id: _persist_finished_run_report(run_id)
    # The AI's decision on a reported weakness is recorded like a person's, under its own name.
    orchestrator.record_weakness_review = lambda run_id, cwe, status, note: store.set_weakness_review(run_id, cwe, status, note, "ai-auto")

    def _record_environment_assets(environment, assets, links):
        """Put what a Run reached into its environment's topology; a Run for an environment that is not registered adds nothing.
        The layer each asset belongs to (Company ... Endpoint) rides in `discovery_source`, which is how the page tells them apart."""
        registered = store.get_environment(environment)
        if not registered:
            return
        for item in assets:
            name = item["name"] or registered.get("tenant") or registered["name"]
            store.upsert_discovered_asset(environment, item["id"], name, item["asset_type"], item["address"], item["description"],
                                          item.get("ip_addresses", []), None, None, f"tempera-run:{item['kind']}")
        for item in links:
            if store.add_environment_asset_link(environment, item["id"], item["from"], item["to"], item["label"]) is None:
                store.update_environment_asset_link(environment, item["id"], item["from"], item["to"], item["label"])

    orchestrator.record_environment_assets = _record_environment_assets
with store._connect() as db:
    db.execute("""CREATE TABLE IF NOT EXISTS product_web_discovery (
        name TEXT PRIMARY KEY REFERENCES registered_environments(name) ON DELETE CASCADE,
        base_url TEXT NOT NULL, candidate TEXT NOT NULL)""")
    db.execute("CREATE TABLE IF NOT EXISTS product_provider (id INTEGER PRIMARY KEY, provider TEXT, model TEXT, endpoint TEXT, secret BLOB)")
    db.execute("CREATE TABLE IF NOT EXISTS product_recon_key (provider TEXT PRIMARY KEY, secret BLOB NOT NULL, updated_at TEXT NOT NULL)")
    # Models added here persist across Runs (unlike the "이번 Run만" one-off models the Run-start form keeps in memory),
    # the way ARTEX's LLM profile pool does: added once, then just a model to pick from every time after.
    db.execute("""CREATE TABLE IF NOT EXISTS llm_providers (
        id INTEGER PRIMARY KEY AUTOINCREMENT, provider TEXT NOT NULL, model TEXT NOT NULL,
        base_url TEXT, secret BLOB, created_at TEXT NOT NULL)""")

@asynccontextmanager
async def lifespan(app):
    stop = Notifier(store, recent_local_alerts).start()
    try:
        yield
    finally:
        stop.set()


app = FastAPI(title="Tempera Console", lifespan=lifespan)
allowed_hosts = [
    value.strip()
    for value in os.getenv("TEMPERA_ALLOWED_HOSTS", "127.0.0.1,localhost,testserver").split(",")
    if value.strip()
]
app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts)


@app.exception_handler(CoordinatorError)
async def coordinator_error(_request: Request, exc: CoordinatorError):
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)


# Operator control without a sign-in. The launcher makes a one-time token for each start and opens /start?control=<token>.
def _hide_from_same_user_processes() -> bool:
    try:
        import ctypes
        return ctypes.CDLL(None, use_errno=True).prctl(4, 0, 0, 0, 0) == 0
    except (OSError, AttributeError, TypeError):
        return False


_CONTROL_HIDDEN = _hide_from_same_user_processes()
_CONTROL_TOKEN = os.environ.pop("TEMPERA_CONTROL_TOKEN", "").strip()
# Anyone who installs the Console can use it: there is no operator/non-operator split unless TEMPERA_CONTROL_GATE=on opts in.
_CONTROL_GATE_OFF = os.environ.get("TEMPERA_CONTROL_GATE", "").strip().lower() != "on"
_CONTROL_COOKIE = "tempera_control"
_CONTROL_SESSIONS: set[str] = set()
_CONTROL_STATE = {"token_spent": False, "deadline": time.monotonic() + 600}
_READ_ONLY_METHODS = {"GET", "HEAD", "OPTIONS"}


def _needs_operator(request: Request) -> bool:
    return request.method not in _READ_ONLY_METHODS and request.url.path.startswith("/api/")


def _has_control(request: Request) -> bool:
    if _CONTROL_GATE_OFF:
        return True
    presented = request.cookies.get(_CONTROL_COOKIE, "").encode()
    return any(hmac.compare_digest(presented, known.encode()) for known in list(_CONTROL_SESSIONS))


def _redeem_control_token(given: str) -> str | None:
    if not _CONTROL_TOKEN or _CONTROL_STATE["token_spent"] or time.monotonic() > _CONTROL_STATE["deadline"]:
        return None
    if not hmac.compare_digest(given.encode(), _CONTROL_TOKEN.encode()):
        return None
    _CONTROL_STATE["token_spent"] = True
    session = secrets.token_urlsafe(32)
    _CONTROL_SESSIONS.add(session)
    return session


@app.middleware("http")
async def operator_control(request: Request, call_next):
    if request.method == "GET" and "control" in request.query_params:
        session = _redeem_control_token(request.query_params["control"])
        if session:
            reply = RedirectResponse(request.url.path, status_code=303)
            reply.set_cookie(_CONTROL_COOKIE, session, max_age=2592000, httponly=True, samesite="strict", path="/")
            return reply
    if _needs_operator(request) and not _has_control(request):
        return JSONResponse({"detail": "운영자 제어 권한이 없습니다. Tempera 바로가기로 Console을 여세요."}, 403)
    return await call_next(request)


@app.middleware("http")
async def same_origin(request: Request, call_next):
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        if request.headers.get("sec-fetch-site") == "cross-site" or (origin and origin != str(request.base_url).rstrip("/")):
            return JSONResponse({"detail": "외부 출처의 쓰기 요청입니다."}, 403)
    return await call_next(request)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "입력값 형식을 확인하세요."}, 422)


@app.get("/api/healthz")
def health():
    release = packaged_release.read_text().strip() if packaged_release.is_file() else "workspace"
    # What this installation can actually do. recon is part of the image; a development checkout's /input/agent mount may supply its own.
    return {"status": "ok", "console_release": release, "execution_mode": execution_mode,
            "capabilities": {"recon": RECON_ENTRY.is_file()}}


@app.get("/api/auth/me")
def auth():
    return {"enabled": False, "authenticated": False, "providers": [], "user": None}


@app.get("/api/env/status")
def components():
    if coordinator_client:
        return orchestrator.environment_status()
    if orchestrator is None:
        return {}
    return local_component_status()


def _probe_service(url: str) -> dict:
    """One reachability probe of a sibling container: ready with its latency, or offline.

    A name this deployment does not define (the development and standalone stacks start only the Console and the
    Gateway Controller) cannot be resolved, which is "not part of this install", not a service that went down.
    """
    host = urlsplit(url).hostname or ""
    try:
        socket.getaddrinfo(host, None)
    except OSError:
        return {"status": "not_configured"}
    started = time.monotonic()
    try:
        response = httpx.get(url, timeout=2.0)
        response.raise_for_status()
    except httpx.HTTPError:
        return {"status": "offline"}
    return {"status": "ready", "latency_ms": round((time.monotonic() - started) * 1000)}


def local_component_status() -> dict:
    """The standalone release runs the Agent inside the Console, so what can be down is the Gateway Controller and the Tool Runner."""
    gateway = os.getenv("TEMPERA_GATEWAY_CONTROLLER_URL", "").strip().rstrip("/")
    runner = os.getenv("TEMPERA_TOOL_RUNNER_URL", "").strip().rstrip("/")
    probes = {"gateway": f"{gateway}/api/status" if gateway else "", "tool_runner": f"{runner}/healthz" if runner else ""}
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {name: pool.submit(_probe_service, url) for name, url in probes.items() if url}
        return {name: futures[name].result() if name in futures else {"status": "not_configured"} for name in probes}


@app.get("/api/settings/assessment-auto-review")
def auto_review():
    return {"enabled":True, "mode":"ai-auto", "reviewed_by":"ai-auto"}


def archived_environment_names():
    for root in loader.dirs():
        if name := summary(root).get("environment"):
            yield name


@app.get("/api/findings/environments")
def finding_environments():
    # Findings/asset graphs must follow the current environment registry.
    # Archived Run records are evidence, not live environments; including
    # their names resurrects environments that the user already deleted.
    return sorted(item["name"] for item in store.list_environments())


def descriptor(row):
    return {**row, **environment_extras(row), "display_name": row["name"], "browser_url": row["base_url"], "status": "pending",
            "status_kind": "connectivity", "status_reason": "연결 상태 미측정", "registered": True,
            "management": "external", "adapter": None, "capabilities": {"reset": False}}


@app.get("/api/environments")
def environments(request: Request, probe: bool = True):
    rows = store.list_environments()
    if not probe:
        # Callers that only need names and metadata skip the per-target connection check, which is what makes this list slow.
        return [descriptor(row) for row in rows]
    # Keep the list view honest: the registered URL is localhost from the
    # user's perspective, but the Console container probes it through the
    # Docker host gateway just like the runner does. Probes run together so
    # one unreachable target costs one timeout, not one per environment.
    def probe_row(row):
        return test_environment_connection(ConnectionTestRequest(base_url=row["base_url"]), request)
    if len(rows) > 1:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=min(len(rows), 16)) as pool:
            probes = list(pool.map(probe_row, rows))
    else:
        probes = [probe_row(row) for row in rows]
    result = []
    for row, probe in zip(rows, probes):
        item = descriptor(row)
        item.update(
            status="connected" if probe["reachable"] else "offline",
            status_kind="connectivity",
            status_reason=probe["reason"],
        )
        result.append(item)
    return result


def address(value, bare=False):
    value = value.strip()
    if bare and "://" not in value:
        value = "http://" + value
    try:
        parts = urlsplit(value)
        # URL fragments are browser-only (for example a SPA route `/#/`); they
        # are never sent in the HTTP request and must not make a valid target fail.
        value = parts._replace(fragment="").geturl()
        parts = urlsplit(value)
        if (parts.scheme not in ("http", "https") or not parts.hostname or parts.username is not None
                or parts.password is not None or "\\" in value or not value.isprintable()
                or any(c.isspace() for c in value) or parts.port == 0):
            raise ValueError()
        httpx.URL(value)
    except (ValueError, httpx.InvalidURL, UnicodeError):
        raise HTTPException(422, "base_url: IP 또는 HTTP(S) 주소를 확인하세요.")
    return value


RECON_DIR = STATE / "recon"
# Recon ships inside the image (/opt/tempera/recon); a development checkout's mount at /input/agent, when it has one, wins.
RECON_ROOT = next((root for root in (INPUT / "agent", Path("/opt/tempera/recon")) if (root / "tempera_recon" / "__main__.py").is_file()),
                  Path("/opt/tempera/recon"))
RECON_ENTRY = RECON_ROOT / "tempera_recon" / "__main__.py"
_RECON_PROVIDERS = ("deepseek", "ollama", "openai", "anthropic", "litellm")
_RECON_ENV_KEYS = {
    "ollama": ("OLLAMA_API_KEY",),
    "openai": ("OPENAI_API_KEY",),
    "anthropic": ("ANTHROPIC_API_KEY",),
    "litellm": ("LITELLM_API_KEY", "LITELLM_PROXY_API_KEY"),
}


def stored_recon_key(provider: str) -> str | None:
    with store._connect() as db:
        row = db.execute("SELECT secret FROM product_recon_key WHERE provider=?", (provider,)).fetchone()
    return cipher.decrypt(row["secret"]).decode() if row else None


def recon_key(provider: str) -> str | None:
    if saved := stored_recon_key(provider):
        return saved
    if provider == "deepseek":
        row, api_key = provider_credentials()
        return api_key if row is None or row["provider"].strip().lower() == "deepseek" else None
    return next((value for name in _RECON_ENV_KEYS.get(provider, ())
                 if (value := os.getenv(name, "").strip())), None)


def recon_requires_key(provider: str) -> bool:
    if provider == "ollama":
        base = os.getenv("OLLAMA_BASE_URL", "https://ollama.com")
    elif provider == "litellm":
        base = os.getenv("LITELLM_PROXY_URL") or os.getenv("LITELLM_API_BASE") or ""
    else:
        return True
    return urlsplit(base).hostname not in {"localhost", "127.0.0.1", "::1"}


def save_recon_key(provider: str, secret: str) -> None:
    encrypted = cipher.encrypt(secret.encode())
    with store._connect() as db:
        db.execute("INSERT OR REPLACE INTO product_recon_key(provider,secret,updated_at) VALUES (?,?,?)",
                   (provider, encrypted, store._now()))


@app.get("/api/recon/key-status")
def recon_key_status():
    providers = ("deepseek", "ollama", "openai", "anthropic", "litellm")
    return {provider: {"has_key": bool(recon_key(provider)),
                       "requires_key": recon_requires_key(provider)}
            for provider in providers}


def active_recon_choice() -> tuple[str, str, str | None]:
    """The active LLM as a recon provider, model and key, for a request that names none."""
    row, key = provider_credentials()
    provider = (row["provider"] if row else DEFAULT_DEEPSEEK_PROFILE["provider"]).strip().lower()
    model = ((row["model"] if row else DEFAULT_DEEPSEEK_PROFILE["model"]) or "").strip()
    if provider not in _RECON_PROVIDERS or not model:
        raise HTTPException(422, "활성 LLM은 recon에서 쓸 수 없습니다. recon 제공자와 모델을 선택하세요.")
    return provider, model, key


def recon_preflight(body: EnvironmentCreate, active_key: str | None = None) -> None:
    if not (body.recon_provider and body.recon_model and body.recon_model.strip()):
        raise HTTPException(422, "recon 제공자와 모델을 선택하세요.")
    submitted_key = body.recon_api_key.get_secret_value() if body.recon_api_key is not None else ""
    if submitted_key and (submitted_key != submitted_key.strip() or not submitted_key.isprintable()):
        raise HTTPException(422, "recon API 키 형식을 확인하세요.")
    target = body.base_url.strip()
    try:
        ipaddress.ip_address(target)
    except ValueError:
        if not target.lower().startswith(("http://", "https://")):
            raise HTTPException(422, "recon 대상은 IP 또는 HTTP(S) URL이어야 합니다.")
        address(target)
    RECON_DIR.mkdir(parents=True, exist_ok=True)
    if not RECON_ENTRY.is_file():
        raise HTTPException(503, "자동 recon은 이 설치본에 포함되어 있지 않습니다. 환경 등록은 자동 recon 없이 진행하거나, "
                                 "tempera_recon 폴더를 /input/agent(호스트의 attacker 폴더)에 배치한 뒤 다시 시도하세요.")
    if body.recon_provider == "litellm" and not (os.getenv("LITELLM_PROXY_URL") or os.getenv("LITELLM_API_BASE")):
        raise HTTPException(422, "recon LiteLLM 모델의 LITELLM_PROXY_URL 설정이 필요합니다.")
    if recon_requires_key(body.recon_provider) and not (submitted_key or active_key or recon_key(body.recon_provider)):
        raise HTTPException(422, f"recon {body.recon_provider} 모델의 API 키를 입력하세요.")


def recon_status(job_id: str, **changes) -> None:
    RECON_DIR.mkdir(parents=True, exist_ok=True)
    path = RECON_DIR / f"{job_id}.json"
    previous = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"id": job_id}
    previous.update(changes, updated_at=datetime.now(timezone.utc).isoformat())
    temp = RECON_DIR / f"{job_id}.tmp"
    temp.write_text(json.dumps(previous, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def run_recon_job(job_id: str, target: str, provider: str, model: str, active_key: str | None = None) -> None:
    recon_status(job_id, status="running")
    env = os.environ.copy()
    env["PYTHONPATH"] = str(RECON_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    args = [sys.executable, "-m", "tempera_recon", "agent-ip", target,
            "--database", str(RECON_DIR / f"{job_id}.sqlite"),
            "--provider", provider, "--model", model, "--max-scans", "3"]
    try:
        api_key = active_key or recon_key(provider)
        if provider == "deepseek":
            row = profile_row()
            if api_key:
                env["LITELLM_API_KEY"] = api_key
            args[args.index("--provider") + 1] = "litellm"
            endpoint = (row["endpoint"] or "").strip() if row and row["provider"].strip().lower() == "deepseek" else ""
            endpoint = endpoint or "https://api.deepseek.com/v1"
            args.extend(["--base-url", endpoint])
        elif api_key:
            env[_RECON_ENV_KEYS[provider][0]] = api_key
        with (RECON_DIR / f"{job_id}.result.json").open("w", encoding="utf-8") as output, \
             (RECON_DIR / f"{job_id}.stderr.log").open("w", encoding="utf-8") as errors:
            completed = subprocess.run(args, env=env, stdout=output, stderr=errors,
                                       timeout=900, check=False)
        if completed.returncode:
            recon_status(job_id, status="failed", error="tempera_recon 실행에 실패했습니다. 서버 로그를 확인하세요.")
        else:
            result = json.loads((RECON_DIR / f"{job_id}.result.json").read_text(encoding="utf-8"))
            recon_status(job_id, status=result.get("status", "completed"), seed_ip=result.get("seed_ip"), scan_count=len(result.get("scan_reports", [])), summary=result.get("model_summary", ""))
    except (OSError, ValueError, TypeError, subprocess.TimeoutExpired) as exc:
        logging.getLogger("uvicorn.error").exception("recon job %s failed", job_id)
        recon_status(job_id, status="failed", error=type(exc).__name__)


@app.get("/api/recon/jobs/{job_id}")
def recon_job(job_id: str):
    if not re.fullmatch(r"[0-9a-f]{32}", job_id):
        raise HTTPException(404, "recon job not found")
    path = RECON_DIR / f"{job_id}.json"
    if not path.is_file():
        raise HTTPException(404, "recon job not found")
    return json.loads(path.read_text(encoding="utf-8"))


def latest_recon_job(environment: str) -> dict | None:
    if not RECON_DIR.is_dir():
        return None
    for path in sorted((item for item in RECON_DIR.glob("*.json") if re.fullmatch(r"[0-9a-f]{32}\.json", item.name)), key=lambda item: item.stat().st_mtime, reverse=True):
        try:
            item = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if item.get("environment") == environment:
            return item
    return None


def recon_inventory(environment: str) -> dict:
    """Project observed recon evidence into stable IP, URL and identifier nodes."""
    job = latest_recon_job(environment)
    empty = {"environment": environment, "job_id": job.get("id") if job else None,
             "assets": [], "links": []}
    if not job or job.get("status") not in {"completed", "model_stopped_without_summary"}:
        return empty
    job_id = job.get("id", "")
    if not re.fullmatch(r"[0-9a-f]{32}", job_id):
        return empty
    try:
        result = json.loads((RECON_DIR / f"{job_id}.result.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return empty
    if not isinstance(result, dict):
        return empty

    assets: dict[tuple[str, str], dict] = {}
    links: dict[str, dict] = {}
    port_map: dict[str, dict[tuple[str, int], dict]] = {}

    def add(kind: str, identifier: str, via=()) -> dict | None:
        if not isinstance(kind, str) or not isinstance(identifier, str):
            return None
        kind, identifier = kind.strip().lower(), identifier.strip()
        if not kind or not identifier or len(kind) > 64 or len(identifier) > 300 or not identifier.isprintable():
            return None
        if kind == "ip":
            try:
                identifier = str(ipaddress.ip_address(identifier))
            except ValueError:
                return None
        if kind == "url":
            parsed = urlsplit(identifier)
            if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
                return None
        identity_kind = kind if kind in {"ip", "url"} else "other"
        key = (kind, identifier)
        if key not in assets:
            digest = hashlib.sha256((kind + ":" + identifier).encode()).hexdigest()[:20]
            asset_type = "network-device" if kind == "ip" else "web" if kind == "url" else "service" if kind == "service" else "other"
            display = identifier
            if kind == "url":
                parsed = urlsplit(identifier)
                display = f"{parsed.scheme.upper()} {parsed.port or (443 if parsed.scheme == 'https' else 80)} · {parsed.hostname}"
            elif kind == "service" and re.fullmatch(r".+:tcp:[0-9]+", identifier):
                display = "TCP " + identifier.rsplit(":", 1)[1]
            elif identity_kind == "other":
                display = f"{kind}: {identifier}"
            assets[key] = {"id": f"recon-{identity_kind}-{digest}",
                           "name": display,
                           "asset_type": asset_type, "address": identifier,
                           "description": None, "identity_kind": identity_kind,
                           "source_kind": kind, "discovery_source": "tempera_recon",
                           "observed_via": [], "ports": []}
        asset = assets[key]
        for source in via if isinstance(via, (list, tuple)) else ():
            if isinstance(source, str) and source not in asset["observed_via"] and len(source) <= 100:
                asset["observed_via"].append(source)
        return asset

    def connect(origin: dict | None, target: dict | None, label: str) -> None:
        if not origin or not target or origin["id"] == target["id"]:
            return
        identity = origin["id"] + "|" + target["id"] + "|" + label
        link_id = "recon-link-" + hashlib.sha256(identity.encode()).hexdigest()[:20]
        links[link_id] = {"id": link_id, "from_asset_id": origin["id"],
                          "to_asset_id": target["id"], "label": label}

    def add_port(asset: dict | None, protocol: str, port: int, scan: int, service: dict | None = None,
                 observed: bool = True) -> None:
        if not asset or protocol != "tcp" or not isinstance(port, int) or not 1 <= port <= 65535:
            return
        record = port_map.setdefault(asset["id"], {}).setdefault((protocol, port),
            {"protocol": protocol, "port": port, "observed": False, "observed_in": []})
        record["observed"] = record["observed"] or observed
        if observed and scan not in record["observed_in"]:
            record["observed_in"].append(scan)
        if service:
            for field in ("application", "http_status", "server", "title"):
                if service.get(field) is not None and service.get(field) != "":
                    record[field] = service[field]

    seed = add("ip", result.get("seed_ip", ""), ["explicit_seed"])
    requested = result.get("requested_target", "")
    if isinstance(requested, str) and requested.lower().startswith(("http://", "https://")):
        target_url = add("url", requested, ["requested_target"])
        connect(target_url, seed, "해석된 IP")
        if target_url:
            try:
                parsed = urlsplit(requested)
                add_port(target_url, "tcp", parsed.port or (443 if parsed.scheme == "https" else 80), 0, observed=False)
            except ValueError:
                pass

    for scan_number, report in enumerate(result.get("scan_reports", []), start=1):
        if not isinstance(report, dict):
            continue
        for item in report.get("registered_assets", []):
            if not isinstance(item, dict) or not isinstance(item.get("key"), dict):
                continue
            key = item["key"]
            add(key.get("kind"), key.get("identifier"), item.get("observed_via"))
        for service in report.get("observed_services", []):
            if not isinstance(service, dict):
                continue
            ip_node = add("ip", service.get("ip", ""))
            port = service.get("port")
            protocol = service.get("protocol")
            add_port(ip_node, protocol, port, scan_number, service)
            if ip_node and protocol == "tcp" and isinstance(port, int):
                service_node = add("service", f"{ip_node['address']}:tcp:{port}")
                add_port(service_node, "tcp", port, scan_number, service)
            application = service.get("application")
            if ip_node and application in {"http", "https"} and isinstance(service.get("http_status"), int) and isinstance(port, int) and 1 <= port <= 65535:
                default_port = 443 if application == "https" else 80
                origin = f"{application}://{ip_node['address']}" + (f":{port}" if port != default_port else "")
                url_node = add("url", origin, ["http_response"])
                add_port(url_node, "tcp", port, scan_number, service)
                connect(url_node, ip_node, "HTTP 응답")
        for relation in report.get("candidate_relationships", []):
            if not isinstance(relation, dict):
                continue
            origin, target = relation.get("from"), relation.get("to")
            if not isinstance(origin, dict) or not isinstance(target, dict):
                continue
            from_node = add(origin.get("kind"), origin.get("identifier"))
            to_node = add(target.get("kind"), target.get("identifier"))
            labels = {"service_on_ip": "서비스", "dns_address": "DNS", "resolves_to": "DNS",
                      "observed_name": "관측 이름", "observed_ip_reference": "참조 IP"}
            connect(from_node, to_node, labels.get(relation.get("kind"), str(relation.get("kind", "관계"))[:80]))

    for asset in assets.values():
        asset["ports"] = sorted(port_map.get(asset["id"], {}).values(),
                                key=lambda item: (item["protocol"], item["port"]))
        for port in asset["ports"]:
            port["observed_in"].sort()
        if asset["ports"]:
            asset["description"] = "TCP " + ", ".join(str(item["port"]) for item in asset["ports"])
    order = {"ip": 0, "url": 1, "other": 2}
    return {"environment": environment, "job_id": job_id,
            "assets": sorted(assets.values(), key=lambda item: (order[item["identity_kind"]], item["name"])),
            "links": list(links.values())}


@app.get("/api/environments/{name}/recon-assets")
def environment_recon_assets(name: str):
    registered_row(name)
    return recon_inventory(name)


@app.post("/api/environments", status_code=201)
def register(body: EnvironmentCreate, background_tasks: BackgroundTasks):
    values = body.model_dump(exclude={"auto_run", "auto_recon", "recon_provider", "recon_model", "recon_api_key"})
    values["name"] = body.name.strip()
    if (not values["name"] or values["name"] in (".", "..", "__all__", "__shared__", "test-connection")
            or not values["name"].isprintable() or re.search(r"[/\\?#%]", values["name"])):
        raise HTTPException(422, "name must be valid URL path text")
    values["base_url"] = address(body.base_url, bare=True)
    validate_scope(values)
    if body.auto_run and body.asset_type not in ("web-app", "api"):
        # The automatic Assessment is a web test; a machine or a device would be tested as if it were a site.
        raise HTTPException(422, "자동 Assessment는 Web 앱과 API 환경에서만 사용할 수 있습니다.")
    active_key = None
    if body.auto_recon:
        if not body.recon_provider:
            provider, model, active_key = active_recon_choice()
            body = body.model_copy(update={"recon_provider": provider, "recon_model": model})
        recon_preflight(body, active_key)
    row = store.add_environment(**values)
    if not row:
        raise HTTPException(409, "environment already exists")
    if body.auto_recon and body.recon_api_key is not None:
        submitted_key = body.recon_api_key.get_secret_value()
        if submitted_key:
            save_recon_key(body.recon_provider, submitted_key)
    store.add_audit("local", "environment.register", "environment", row["name"], detail={"stage": row["stage"], "auto_recon": body.auto_recon, "auto_run": body.auto_run})
    result = descriptor(row)
    if body.auto_recon:
        job_id = uuid.uuid4().hex
        recon_status(job_id, environment=row["name"], target=body.base_url.strip(), provider=body.recon_provider, model=body.recon_model.strip(), status="queued")
        background_tasks.add_task(run_recon_job, job_id, body.base_url.strip(), body.recon_provider, body.recon_model.strip(), active_key)
        result["recon_job"] = {"id": job_id, "status": "queued"}
    if body.auto_run:
        if not orchestrator:
            raise HTTPException(409, "환경은 등록됐지만 자동 Assessment를 시작하지 못했습니다: 실행 서비스가 연결되지 않았습니다.")
        provider_row, provider_key = provider_credentials()
        if provider_row:
            model = (provider_row["model"] or "").strip()
            provider = (provider_row["provider"] or "").strip().lower()
        elif os.getenv("DEEPSEEK_API_KEY", "").strip():
            model = DEFAULT_DEEPSEEK_PROFILE["model"]
            provider = DEFAULT_DEEPSEEK_PROFILE["provider"]
            provider_key = os.environ["DEEPSEEK_API_KEY"].strip()
        else:
            raise HTTPException(409, "환경은 등록됐지만 자동 Assessment를 시작하지 못했습니다: LLM 모델을 먼저 등록하세요.")
        if not model or not provider:
            raise HTTPException(409, "환경은 등록됐지만 자동 Assessment를 시작하지 못했습니다: 활성 LLM 모델 설정이 올바르지 않습니다.")
        auto_config = RunConfig(
            model=model,
            provider=provider,
            provider_api_key=SecretStr(provider_key) if provider_key else None,
            environment=row["name"],
            target_mode="managed",
            target_url=row["base_url"],
            # Automatic Assessment on a registered lab may use approved,
            # non-destructive active-test probes while destructive actions
            # remain disabled by the orchestrator scope.
            http_test_mode="active_test",
            exhaustive_assessment=True,
            minimum_endpoints=40,
            required_assessment_areas=[
                "API surface and endpoint discovery",
                "authentication and authorization",
                "file and directory exposure",
                "input validation and injection resistance",
                "CAPTCHA and rate-limit controls",
            ],
            require_active_test_probes=True,
            required_active_test_methods=["POST", "PUT", "PATCH"],
            run_token_budget=750_000,
            # Planner turns should be concise; evidence remains in the task
            # store and is summarized before the next turn.
            max_tokens=4_000,
            max_steps=240,
            initial_instruction="등록한 웹 대상의 보안 취약점을 Assessment 하세요.",
            label=f"자동 Assessment · {row['name']}",
        )
        try:
            auto_payload = _prepare_run_payload(auto_config)
            auto_run = orchestrator.start(auto_payload, idempotency_key=f"environment-register:{row['name']}:{uuid.uuid4().hex}")
        except (HTTPException, ValueError, httpx.RequestError) as exc:
            if isinstance(exc, HTTPException):
                detail = exc.detail
            elif isinstance(exc, httpx.RequestError):
                detail = _gateway_unreachable_detail()
            else:
                detail = str(exc)
            raise HTTPException(409, f"환경은 등록됐지만 자동 Assessment를 시작하지 못했습니다: {detail}") from exc
        result["run"] = auto_run
    return result


def registered_row(name: str):
    row = store.get_environment(name)
    if not row:
        raise HTTPException(404, "환경을 찾을 수 없습니다.")
    return row


@app.get("/api/environments/{name}")
def environment(name: str):
    row = registered_row(name)
    recent = [item for root in loader.dirs() if (item := summary(root)).get("environment") == name]
    recent.sort(key=lambda item: item.get("started_at") or "", reverse=True)
    return {**row, **environment_extras(row), "description": row.get("description") or "",
            "tenant": row.get("tenant") or "", "registered": True, "runs": recent[:10],
            "excluded_count": scope_rules.count_hosts(row["excluded_hosts"]),
            "recon_job": latest_recon_job(name),
            "recon_assets": recon_inventory(name)["assets"]}


@app.post("/api/environments/test-connection")
def test_environment_connection(body: ConnectionTestRequest, request: Request):
    """Check a declared target without treating mobile enrollment IDs as URLs."""
    if body.asset_type in {"mobile-device", "mobile-application"}:
        enrolled = enrolled_mobile_options()
        if body.asset_type == "mobile-device":
            known = any(item["device_ref"] == body.base_url for item in enrolled)
            reason = "승인된 로컬 Android 기기 등록을 확인했습니다." if known else "승인된 로컬 Android 기기 등록을 찾을 수 없습니다."
        else:
            known = any(body.base_url in item["approved_packages"] for item in enrolled)
            reason = "승인된 Android 앱 등록을 확인했습니다." if known else "승인된 Android 앱 등록을 찾을 수 없습니다."
        return {"reachable": known, "reason": reason, "host": None, "port": None, "latency_ms": None}
    try:
        target = urlsplit(address(body.base_url, bare=True))
    except HTTPException:
        return {"reachable": False, "reason": "주소 형식을 확인하세요.", "host": None,
                "port": None, "latency_ms": None}
    host = target.hostname
    if "://" not in body.base_url and target.port is None:
        # A bare host with no port would be dialled on 80, and a machine that does not serve HTTP would read as refusing.
        return {"reachable": False, "reason": "포트를 함께 입력하세요. 예: 10.20.30.40:22", "host": host,
                "port": None, "latency_ms": None}
    port = target.port if target.port is not None else (443 if target.scheme == "https" else 80)
    server = request.scope.get("server")
    if server and host in {"localhost", "127.0.0.1", "::1"} and port == server[1]:
        return {"reachable": False, "reason": "현재 콘솔 주소입니다.", "host": host,
                "port": port, "latency_ms": None}
    connect_host = "host.docker.internal" if host in {"localhost", "127.0.0.1", "::1"} else host
    started = time.monotonic()
    try:
        with socket.create_connection((connect_host, port), timeout=3):
            outcome, reason = "connected", "TCP 연결에 성공했습니다."
    except socket.gaierror:
        outcome, reason = "dns_error", "호스트 이름을 확인할 수 없습니다."
    except ConnectionRefusedError:
        outcome, reason = "refused", "대상 포트에서 연결을 거부했습니다."
    except TimeoutError:
        outcome, reason = "timeout", "대상 포트의 응답 시간이 초과됐습니다."
    except (OSError, UnicodeError):
        outcome, reason = "failed", "대상 서비스에 연결할 수 없습니다."
    elapsed = round((time.monotonic() - started) * 1000, 1)
    logging.getLogger("uvicorn.error").info(
        "environment.connection_test host=%r port=%d outcome=%s latency_ms=%.1f",
        host, port, outcome, elapsed,
    )
    return {"reachable": outcome == "connected", "reason": reason, "host": host,
            "port": port, "latency_ms": elapsed}


@app.patch("/api/environments/{name}")
def update_environment(name: str, body: EnvironmentUpdate):
    before = registered_row(name)
    values = body.model_dump(exclude_none=True, exclude_unset=True)
    if "base_url" in values:
        values["base_url"] = address(values["base_url"], bare=True)
    validate_scope(values)
    row = store.update_environment(name, values)
    if not row:
        raise HTTPException(404, "환경을 찾을 수 없습니다.")
    changes = audit_log.diff(audit_log.snapshot(before), audit_log.snapshot(row))
    if changes:
        store.add_audit("local", "environment.update", "environment", name, changes, {"groups": audit_log.groups(changes)})
    return environment(name)


@app.delete("/api/environments/{name}", status_code=204)
def unregister_environment(name: str):
    if not store.delete_environment(name):
        raise HTTPException(404, "환경을 찾을 수 없습니다.")
    store.add_audit("local", "environment.delete", "environment", name)


@app.get("/api/environments/{name}/readiness")
def environment_readiness(name: str, request: Request):
    row = registered_row(name)
    result = test_environment_connection(ConnectionTestRequest(base_url=row["base_url"]), request)
    now = datetime.now(timezone.utc)
    checks = readiness.evaluate(row, now, "active" if result["reachable"] else "offline")
    return {"environment": name, "checked_at": now.isoformat(), "checks": checks,
            "status_reason": result["reason"], **readiness.summarize(checks)}


@app.post("/api/environments/{name}/asset-discovery")
def discover_web_asset(name: str, body: AssetDiscoveryRequest):
    row = registered_row(name)
    if body.provider != "registered_endpoint" or row["asset_type"] != "web-app" or body.openapi_path.strip():
        raise HTTPException(422, "웹 앱 환경에서 등록 주소 확인을 선택하세요.")
    observation = {"id": str(uuid.uuid4()), "observed_at": store._now(), "environment": name,
                   "scope": "registered_endpoint", "coverage": "등록한 주소의 HTTP 상태와 응답 헤더 2개"}
    try:
        candidate = web_candidate(row, body.endpoint_token.get_secret_value().strip(), observation)
    except HTTPException as exc:
        store.record_environment_discovery_status(name, body.provider, "", "error", error=exc.detail)
        raise
    observation.update(url=candidate["address"], finished_at=store._now())
    web_review_run.publish(observation, RUNS)
    loader.invalidate_listing()
    with store._connect() as db:
        db.execute("INSERT OR REPLACE INTO product_web_discovery VALUES (?, ?, ?)",
                   (name, row["base_url"], json.dumps(candidate)))
    store.record_environment_discovery_status(name, body.provider, "", "success", candidate_count=1)
    logging.getLogger("uvicorn.error").info("web asset discovery run_id=%s environment=%r result=%s", observation["id"], name, candidate["description"])
    return {"environment": name, "provider": body.provider, "candidates": [candidate], "run_id": observation["id"]}


@app.get("/api/environments/{name}/asset-discovery/status")
def discovery_status(name: str):
    registered_row(name)
    return store.list_environment_discovery_status(name)


@app.post("/api/environments/{name}/asset-discovery/import")
def import_web_asset(name: str, body: AssetDiscoveryImport):
    row = registered_row(name)
    with store._connect() as db:
        record = db.execute("SELECT candidate FROM product_web_discovery WHERE name=? AND base_url=?",
                            (name, row["base_url"])).fetchone()
    candidate = json.loads(record["candidate"]) if record else None
    if (row["asset_type"] != "web-app" or not candidate or len(body.candidates) != 1
            or body.candidates[0].id != candidate["id"]):
        raise HTTPException(409, "등록 주소를 다시 확인하고 발견한 자산을 선택하세요.")
    asset, created = store.upsert_discovered_asset(
        name, candidate["id"], candidate["name"], candidate["asset_type"], candidate["address"],
        candidate["description"], candidate["ip_addresses"], None, candidate["platform"], candidate["discovery_source"])
    return {"environment": name, "created": [asset] if created else [], "updated": [] if created else [asset],
            "skipped": [], "links": []}


@app.get("/api/environments/{name}/topology")
def environment_topology(name: str):
    if not store.get_environment(name):
        if name in archived_environment_names():
            return {"environment": name, "assets": [], "links": [], "source": "run_history"}
        raise HTTPException(404, "환경을 찾을 수 없습니다.")
    assets = store.list_environment_assets(name)
    links = store.list_environment_asset_links(name)
    recon = recon_inventory(name)
    by_id = {asset["id"]: asset for asset in assets}
    by_address = {asset["address"]: asset for asset in assets if asset.get("address")}
    remap = {}
    for item in recon["assets"]:
        existing = by_address.get(item["address"]) or by_id.get(item["id"])
        if existing:
            remap[item["id"]] = existing["id"]
            existing["identity_kind"] = item["identity_kind"]
            existing["source_kind"] = item["source_kind"]
            existing["ports"] = item["ports"]
            existing["observed_via"] = item["observed_via"]
        else:
            assets.append(item)
            by_id[item["id"]] = item
    known_links = {link["id"] for link in links}
    for item in recon["links"]:
        origin = remap.get(item["from_asset_id"], item["from_asset_id"])
        target = remap.get(item["to_asset_id"], item["to_asset_id"])
        if origin != target and item["id"] not in known_links:
            links.append({**item, "from_asset_id": origin, "to_asset_id": target})
    return {"environment": name, "assets": assets, "links": links,
            "source": "inventory+recon" if recon["assets"] else "inventory"}


def _agent_task_databases(root: Path) -> list[Path]:
    """Task databases of a Run: console-launched (agent/runs/*) or a finished native export (Run root)."""
    found = sorted((root / "agent" / "runs").glob("*/tasks.sqlite3"))
    native = root / "tasks.sqlite3"
    if native.is_file() and not native.is_symlink():
        found.append(native)
    return found


def _run_finding_provenance(root: Path) -> list[dict]:
    """Recover finding-to-intent-to-endpoint provenance from the Run's local agent graph."""
    records = []
    for database in _agent_task_databases(root):
        try:
            with closing(sqlite3.connect(f"file:{database.as_posix()}?mode=ro", uri=True)) as db:
                db.row_factory = sqlite3.Row
                records.extend(dict(row) for row in db.execute(
                    "SELECT fr.cwe_id,fr.name,n.text AS source_intent,a.asset_key AS endpoint_url "
                    "FROM finding_records fr "
                    "LEFT JOIN edges e ON e.target=fr.node_id AND e.relation='yields' "
                    "LEFT JOIN nodes n ON n.id=e.source AND n.kind='intent' "
                    "LEFT JOIN finding_assets fa ON fa.finding_id=fr.id "
                    "LEFT JOIN assets a ON a.id=fa.asset_id AND a.kind='endpoint' "
                    "WHERE fr.status='confirmed' ORDER BY fr.id"
                ))
        except (OSError, sqlite3.Error):
            continue
    return records


def _extract_finding_components(finding: dict, base_url: str) -> list[str]:
    """Extract target endpoint URLs from a finding's summary text and map them to the environment's base_url.

    The agent reports findings against URLs like ``http://host.docker.internal:3000/rest/user/login``
    while the topology registers assets under the environment's own base_url (e.g. ``http://localhost:3000``).
    This helper extracts every HTTP(S) URL from the summary prose, deduplicates by path, and rewrites
    each one so its scheme+host+port match the environment's registered base_url.
    """
    if not base_url:
        return []
    urls = [finding.get("target_url"), *(finding.get("target_urls") or [])]
    summary_text = finding.get("summary") or ""
    urls.extend(re.findall(r'https?://[^\s)"\',<>]+', summary_text))
    components: list[str] = []
    seen_paths: set[str] = set()
    base = base_url.rstrip("/")
    for url in urls:
        if not isinstance(url, str) or not url.strip():
            continue
        url = url.rstrip(".,;:")          # strip trailing punctuation that clings to URLs in prose
        try:
            parsed = urlsplit(url)
            path = parsed.path.rstrip("/") or "/"
            # Include query string when present (e.g. ?id=1) for more precise matching
            full_path = path + (f"?{parsed.query}" if parsed.query else "")
            if full_path in seen_paths:
                continue
            seen_paths.add(full_path)
            components.append(f"{base}{full_path}")
        except Exception:
            continue
    return components


@app.get("/api/environments/{name}/findings")
def findings_for(name: str, since: datetime | None = None, until: datetime | None = None):
    selected = []
    unclassified = []
    environments_list = store.list_environments()
    registered_names = {item["name"] for item in environments_list}
    all_environments = name == "__all__"
    # Pre-build a lookup of environment name → base_url so we can rewrite finding URLs.
    base_urls: dict[str, str] = {item["name"]: (item.get("base_url") or "") for item in environments_list}
    for root in loader.dirs():
        item = summary(root)
        environment = item.get("environment")
        if ((all_environments and (not environment or environment in registered_names)) or environment == name) and in_period(item.get("started_at"), since, until):
            env_base_url = base_urls.get(environment, "")
            cwes = {key: {"id": key} for key in scenario_catalog.get(item.get("scenario"), {}).get("cwe_ids", [])}
            provenance = _run_finding_provenance(root)
            for finding in (item.get("assessment") or {}).get("findings") or []:
                if not isinstance(finding, dict):
                    continue
                # Keep observations without a trusted CWE/CVE mapping visible. They are
                # not weaknesses in the CWE aggregate, but silently dropping them makes
                # a real problem look like a clean Run.
                if not valid_cwe(finding.get("cwe_id")):
                    unclassified.append({
                        "run_id": item.get("run_id"),
                        "started_at": item.get("started_at"),
                        "title": finding.get("title") or finding.get("name") or "Finding",
                        "summary": finding.get("summary"),
                        "severity": finding.get("severity"),
                        "classification_state": "unclassified",
                    })
                    continue
                if isinstance(finding, dict) and (key := valid_cwe(finding.get("cwe_id"))):
                    entry = cwes.setdefault(key, {"id": key})
                    entry["name"] = finding.get("title") or entry.get("name")
                    title = str(finding.get("title") or "").strip().casefold()
                    source_urls = []
                    for record in provenance:
                        if record.get("cwe_id") != key or str(record.get("name") or "").strip().casefold() != title:
                            continue
                        try:
                            intent = json.loads(record.get("source_intent") or "{}")
                        except (TypeError, ValueError):
                            intent = {}
                        url = intent.get("url") if isinstance(intent, dict) else None
                        url = url or record.get("endpoint_url")
                        if isinstance(url, str) and url not in source_urls:
                            source_urls.append(url)
                    linked_finding = {**finding, "target_urls": source_urls}
                    components = _extract_finding_components(linked_finding, env_base_url)
                    entry["affected_components"] = list(dict.fromkeys(
                        [*(entry.get("affected_components") or []), *components]
                    ))
                    entry["evidence_refs"] = list(dict.fromkeys(
                        [*(entry.get("evidence_refs") or []), *(finding.get("evidence_refs") or [])]
                    ))
            selected.append({**item, "finding_cwes": list(cwes.values()),
                             "weakness_reviews": store.weakness_reviews(item["run_id"])})
    derived = findings.derive(selected, {}, None)
    roots = {root.name: root for root in loader.dirs()}
    for finding in derived.get("findings", []):
        # independent verification is its own column of the truth, next to the status the Console's review gives
        finding["verification"] = finding_verification.summarize(
            finding["id"], [*(finding.get("before_run_ids") or []), *(finding.get("after_run_ids") or [])], roots)
    return {"environment": name, "patches": [], "patch_id": None, "unclassified_findings": unclassified, **derived}


@app.get("/api/environments/{name}/assets")
def environment_assets(name: str):
    return store.list_environment_assets(name)


@app.get("/api/mobile/enrollments")
def mobile_enrollments():
    """Safe enrollment choices; local serials stay on the connector host."""
    return {"enrollments": enrolled_mobile_options()}


class MobileEnrollmentCreate(BaseModel):
    device_ref: str
    package_name: str


@app.get("/api/mobile/emulators")
def mobile_emulators():
    """Local, emulator-only discovery for Console enrollment; no raw serials leave the host."""
    return {"emulators": discover_emulator_options()}


@app.post("/api/mobile/enrollments")
def create_mobile_enrollment(body: MobileEnrollmentCreate):
    try:
        return enroll_emulator(body.device_ref, body.package_name)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/api/environments/{name}/asset-links")
def environment_links(name: str):
    return store.list_environment_asset_links(name)


@app.post("/api/environments/{environment}/asset-links", status_code=201)
def add_environment_asset_link(environment: str, body: EnvironmentAssetLinkCreate):
    registered_row(environment)
    known_assets = {item["id"] for item in store.list_environment_assets(environment)}
    if body.from_asset_id not in known_assets or body.to_asset_id not in known_assets:
        raise HTTPException(422, "link assets must belong to the selected environment")
    if body.from_asset_id == body.to_asset_id:
        raise HTTPException(422, "link assets must differ")
    if not body.label.strip():
        raise HTTPException(422, "link label is required")
    created = store.add_environment_asset_link(
        environment, body.id, body.from_asset_id, body.to_asset_id, body.label.strip()
    )
    if created is None:
        raise HTTPException(409, "asset link already exists")
    return created


@app.put("/api/environments/{environment}/asset-links/{link_id}")
def update_environment_asset_link(
    environment: str, link_id: str, body: EnvironmentAssetLinkCreate
):
    registered_row(environment)
    if body.id != link_id:
        raise HTTPException(422, "asset link id cannot change")
    known_assets = {item["id"] for item in store.list_environment_assets(environment)}
    if (
        body.from_asset_id not in known_assets
        or body.to_asset_id not in known_assets
        or body.from_asset_id == body.to_asset_id
    ):
        raise HTTPException(422, "link assets must be distinct assets in the selected environment")
    if not body.label.strip():
        raise HTTPException(422, "link label is required")
    updated = store.update_environment_asset_link(
        environment, link_id, body.from_asset_id, body.to_asset_id, body.label.strip()
    )
    if updated is None:
        raise HTTPException(404, "asset link not found")
    return updated


@app.delete("/api/environments/{environment}/asset-links/{link_id}", status_code=204)
def delete_environment_asset_link(environment: str, link_id: str):
    registered_row(environment)
    if not store.delete_environment_asset_link(environment, link_id):
        raise HTTPException(404, "asset link not found")


@app.post("/api/environments/{environment}/assets", status_code=201)
def add_environment_asset(environment: str, body: EnvironmentAssetCreate):
    registered_row(environment)
    if not body.name.strip():
        raise HTTPException(422, "asset name is required")
    created = store.add_environment_asset(
        environment,
        body.id,
        body.name.strip(),
        body.asset_type,
        (body.address or "").strip() or None,
        (body.description or "").strip() or None,
        body.ip_addresses,
        body.interface_name,
        body.platform,
    )
    if created is None:
        raise HTTPException(409, "asset id already exists in this environment")
    return created


@app.put("/api/environments/{environment}/assets/{asset_id}")
def update_environment_asset(environment: str, asset_id: str, body: EnvironmentAssetCreate):
    registered_row(environment)
    if body.id != asset_id:
        raise HTTPException(422, "asset id cannot change")
    if not body.name.strip():
        raise HTTPException(422, "asset name is required")
    updated = store.update_environment_asset(
        environment,
        asset_id,
        body.name.strip(),
        body.asset_type,
        (body.address or "").strip() or None,
        (body.description or "").strip() or None,
        body.ip_addresses,
        body.interface_name,
        body.platform,
    )
    if updated is None:
        raise HTTPException(404, "asset not found")
    return updated


@app.delete("/api/environments/{environment}/assets/{asset_id}", status_code=204)
def delete_environment_asset(environment: str, asset_id: str):
    registered_row(environment)
    result = store.delete_environment_asset(environment, asset_id)
    if result == "not_found":
        raise HTTPException(404, "asset not found")
    if result == "in_use":
        raise HTTPException(409, "asset is referenced by a saved scenario draft")


@app.get("/api/audit")
def audit_trail(
    entity_type: str | None = None,
    entity_id: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    before: int | None = Query(None, ge=1),
):
    """What was done to environments and who did it, newest first. `next` is the `before` to ask for the following page."""
    entries = store.list_audit(entity_type, entity_id, limit, before)
    return {"entries": entries, "next": entries[-1]["seq"] if len(entries) == limit else None}


@app.get("/api/audit/verify")
def audit_verify():
    """Whether any row of the trail was altered or removed since it was written."""
    return store.verify_audit()


class Profile(BaseModel):
    provider: str = Field(min_length=1, max_length=128)
    model: str = Field(min_length=1, max_length=256)
    endpoint: str = Field(min_length=1, max_length=1000)
    api_key: SecretStr | None = None


def profile_row():
    with store._connect() as db:
        return db.execute("SELECT * FROM product_provider WHERE id=1").fetchone()


def local_deepseek_key(row):
    if coordinator_client:
        return None
    if row and (row["provider"].strip().lower() != "deepseek" or
                row["endpoint"].rstrip("/") not in {"https://api.deepseek.com", "https://api.deepseek.com/v1"}):
        return None
    return os.getenv("DEEPSEEK_API_KEY", "").strip() or None


def provider_credentials():
    """Return the configured provider row and its key without persisting env keys."""
    row = profile_row()
    if row and row["secret"]:
        return row, cipher.decrypt(row["secret"]).decode()
    return row, local_deepseek_key(row)


DEFAULT_DEEPSEEK_PROFILE = {"provider": "deepseek", "model": "deepseek-flash", "endpoint": "https://api.deepseek.com"}


@app.get("/api/product/provider")
def profile():
    row = profile_row()
    if row is None:
        env_key = local_deepseek_key(row)
        return {k: v if env_key else "" for k, v in DEFAULT_DEEPSEEK_PROFILE.items()} | {"has_key": bool(env_key)}
    return {k: row[k] for k in ("provider", "model", "endpoint")} | {
        "has_key": bool(row["secret"] or local_deepseek_key(row))
    }


@app.put("/api/product/provider")
def configure(body: Profile):
    endpoint = address(body.endpoint).rstrip("/")
    if urlsplit(endpoint).query or not body.model.strip() or not body.provider.strip():
        raise HTTPException(422, "Provider, Model, Endpoint를 확인하세요.")
    with store._connect() as db:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute("SELECT * FROM product_provider WHERE id=1").fetchone()
        secret = None
        if body.api_key is not None and body.api_key.get_secret_value():
            secret = cipher.encrypt(body.api_key.get_secret_value().encode())
        elif body.api_key is None and previous and endpoint == previous["endpoint"] and body.provider.strip() == previous["provider"]:
            secret = previous["secret"]
        db.execute("INSERT OR REPLACE INTO product_provider VALUES(1,?,?,?,?)",
                   (body.provider.strip(), body.model.strip(), endpoint, secret))
    return profile()


class LLMProviderCreate(BaseModel):
    provider: str = Field(min_length=1, max_length=128)
    model: str = Field(min_length=1, max_length=256)
    base_url: str | None = Field(default=None, max_length=1000)
    # A local Ollama server authenticates nobody; every other provider needs a key.
    api_key: SecretStr | None = None


class LLMProviderUpdate(BaseModel):
    provider: str = Field(min_length=1, max_length=128)
    model: str = Field(min_length=1, max_length=256)
    base_url: str | None = Field(default=None, max_length=1000)
    api_key: SecretStr | None = None


class LLMProviderTest(BaseModel):
    provider: str = Field(min_length=1, max_length=128)
    model: str = Field(min_length=1, max_length=256)
    base_url: str | None = Field(default=None, max_length=1000)
    api_key: SecretStr | None = None


def _llm_provider_row(row):
    return {"id": row["id"], "provider": row["provider"], "model": row["model"],
            "base_url": row["base_url"], "has_key": bool(row["secret"]), "created_at": row["created_at"]}


@app.get("/api/llm-providers")
def list_llm_providers():
    """Models added once here stay available for every later Run, the way ARTEX's saved LLM profiles do — unlike the "이번 Run만" models the Run-start form only keeps for the session."""
    with store._connect() as db:
        rows = db.execute("SELECT * FROM llm_providers ORDER BY created_at DESC").fetchall()
    return [_llm_provider_row(row) for row in rows]


@app.post("/api/llm-providers", status_code=201)
def add_llm_provider(body: LLMProviderCreate):
    provider = body.provider.strip()
    model = body.model.strip()
    if not provider or not model:
        raise HTTPException(422, "Provider, Model을 확인하세요.")
    base_url = address(body.base_url).rstrip("/") if body.base_url and body.base_url.strip() else None
    key = body.api_key.get_secret_value().strip() if body.api_key else ""
    if not key and provider.lower() != "ollama":
        raise HTTPException(422, "API 키를 입력하세요.")
    secret = cipher.encrypt(key.encode()) if key else None
    with store._connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM llm_providers WHERE model=?", (model,)).fetchone():
            raise HTTPException(409, "이미 추가된 모델입니다.")
        cursor = db.execute(
            "INSERT INTO llm_providers (provider, model, base_url, secret, created_at) VALUES (?,?,?,?,?)",
            (provider, model, base_url, secret, datetime.now(timezone.utc).isoformat()),
        )
        row = db.execute("SELECT * FROM llm_providers WHERE id=?", (cursor.lastrowid,)).fetchone()
    return _llm_provider_row(row)


@app.put("/api/llm-providers/{provider_id}")
def update_llm_provider(provider_id: int, body: LLMProviderUpdate):
    provider = body.provider.strip()
    model = body.model.strip()
    base_url = address(body.base_url).rstrip("/") if body.base_url and body.base_url.strip() else None
    with store._connect() as db:
        previous = db.execute("SELECT * FROM llm_providers WHERE id=?", (provider_id,)).fetchone()
        if previous is None:
            raise HTTPException(404, "LLM 프로필을 찾을 수 없습니다.")
        duplicate = db.execute("SELECT 1 FROM llm_providers WHERE model=? AND id<>?", (model, provider_id)).fetchone()
        if duplicate:
            raise HTTPException(409, "이미 등록된 모델입니다.")
        secret = previous["secret"]
        if body.api_key is not None and body.api_key.get_secret_value():
            secret = cipher.encrypt(body.api_key.get_secret_value().encode())
        if not secret and provider.lower() != "ollama":
            raise HTTPException(422, "API 키를 입력하세요.")
        db.execute("UPDATE llm_providers SET provider=?, model=?, base_url=?, secret=? WHERE id=?",
                   (provider, model, base_url, secret, provider_id))
        row = db.execute("SELECT * FROM llm_providers WHERE id=?", (provider_id,)).fetchone()
    return _llm_provider_row(row)


@app.post("/api/llm-providers/{provider_id}/activate")
def activate_llm_provider(provider_id: int):
    with store._connect() as db:
        row = db.execute("SELECT * FROM llm_providers WHERE id=?", (provider_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "LLM 프로필을 찾을 수 없습니다.")
        endpoint = row["base_url"] or ""
        db.execute("INSERT OR REPLACE INTO product_provider VALUES(1,?,?,?,?)",
                   (row["provider"], row["model"], endpoint, row["secret"]))
    return _llm_provider_row(row) | {"active": True}


@app.post("/api/llm-providers/test")
async def test_llm_provider(body: LLMProviderTest):
    endpoint = address(body.base_url).rstrip("/") if body.base_url and body.base_url.strip() else None
    if not endpoint:
        raise HTTPException(422, "Base URL을 입력하세요.")
    headers = {}
    if body.api_key and body.api_key.get_secret_value():
        headers["Authorization"] = f"Bearer {body.api_key.get_secret_value()}"
    provider = (body.provider or "").strip().lower()
    # Each provider family publishes its model list on a different route. Ollama's native
    # one is /api/tags: /models does not exist on a local server and answers 307 on
    # ollama.com, so probing it reported a correct configuration as broken. A local Ollama
    # server also carries the OpenAI-compatible /v1 suffix in the Console preset while its
    # native routes live at the root, so drop it here too.
    probe_base = endpoint
    if provider == "ollama":
        if probe_base.endswith("/v1"):
            probe_base = probe_base[: -len("/v1")].rstrip("/")
        probe_path = "/api/tags"
    else:
        probe_path = "/models"
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False, trust_env=False) as client:
            response = await client.get(f"{probe_base}{probe_path}", headers=headers)
            response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(502, f"연결 실패: HTTP {exc.response.status_code}") from exc
    except httpx.RequestError as exc:
        raise HTTPException(502, f"연결 실패: {exc}") from exc
    return {"ok": True, "provider": body.provider, "model": body.model,
            "probe": probe_path, "status_code": response.status_code}


@app.delete("/api/llm-providers/{provider_id}", status_code=204)
def delete_llm_provider(provider_id: int):
    with store._connect() as db:
        db.execute("DELETE FROM llm_providers WHERE id=?", (provider_id,))
    return Response(status_code=204)


def saved_llm_providers():
    with store._connect() as db:
        rows = db.execute("SELECT * FROM llm_providers ORDER BY created_at").fetchall()
    return [{"id": row["model"], "provider": row["provider"]} for row in rows]


def saved_llm_provider_key(model: str):
    """The decrypted key of a saved provider by model id, or None when that model isn't one of these."""
    with store._connect() as db:
        row = db.execute("SELECT secret FROM llm_providers WHERE model=?", (model,)).fetchone()
    return cipher.decrypt(row["secret"]).decode() if row and row["secret"] else None


def saved_llm_provider_config(model: str):
    """Return the saved provider transport settings for a model profile."""
    with store._connect() as db:
        row = db.execute("SELECT provider, base_url, secret FROM llm_providers WHERE model=?", (model,)).fetchone()
    if not row:
        return None
    return {
        "provider": row["provider"],
        "base_url": row["base_url"],
        # Empty for a keyless Ollama profile: the provider decides whether to send a
        # header at all, and a Run still needs this profile's base_url.
        "api_key": cipher.decrypt(row["secret"]).decode() if row["secret"] else "",
    }


@app.get("/api/meta/models")
def models():
    # The release has no Model Relay. Model discovery is local and independent
    # of any Coordinator/Gateway catalog service.
    row = profile_row()
    options = json.loads((BASE / "model-catalog.json").read_text(encoding="utf-8"))
    if row:
        configured = {"id": row["model"], "provider": row["provider"]}
        options = [configured, *(item for item in options if item["id"] != configured["id"])]
    known = {item["id"] for item in options}
    options = options + [item for item in saved_llm_providers() if item["id"] not in known]
    return options


@app.get("/api/product/imports")
def imports():
    names = agent_run_ids(INPUT / "agent", INPUT / "agent-runs")
    names.update(gateway_run_ids(INPUT / "gateway"))
    return sorted(names)


class RunEnvironmentChoice(BaseModel):
    environment_id: str | None = Field(None, max_length=128)


def _report_fingerprint(folder: Path) -> str | None:
    """Digest of a Run's report.json: the same Agent Run exported twice has the same one, whatever its folder is called."""
    try:
        path = folder / "report.json"
        return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() and not path.is_symlink() else None
    except OSError:
        return None


def _already_imported(run_id: str) -> str | None:
    """The archived Run that already holds this Agent report, if any (a different folder name does not make it a new Run)."""
    for source in (INPUT / "agent-runs" / run_id, INPUT / "agent" / run_id):
        if fingerprint := _report_fingerprint(source):
            break
    else:
        return None
    for existing in loader.dirs():
        if existing.name != run_id and _report_fingerprint(existing) == fingerprint:
            return existing.name
    return None


def _registered_environment(environment_id: str) -> dict:
    environment = store.get_environment(environment_id)
    if environment is None:
        raise HTTPException(422, "등록되지 않은 환경입니다.")
    return environment


def _environment_link_state(root: Path) -> dict:
    link = environment_link.read(root)
    return {"run_id": root.name, "linked": link,
            "recorded_environment_id": environment_link.recorded_environment_id(root),
            **environment_link.candidates(environment_link.endpoint_urls(root), store.list_environments())}


def _link_run_environment(root: Path, environment_id: str, source: str) -> dict:
    current = environment_link.read(root)
    if current and current["environment_id"] != environment_id:
        raise HTTPException(409, "이미 다른 환경에 연결된 Run입니다.")
    if not current:
        environment_link.write(root, environment_id, source)
        store.add_audit("local-console", "run.environment_link", "run", root.name,
                        detail={"environment_id": environment_id, "source": source})
    loader.invalidate_listing()
    return {"environment_id": environment_id, "source": (current or {}).get("source", source)}


@app.post("/api/product/imports/{run_id}", status_code=201)
def ingest(run_id: str, body: RunEnvironmentChoice | None = None):
    chosen = (body.environment_id or "").strip() if body else ""
    if chosen:
        _registered_environment(chosen)
    if duplicate := _already_imported(run_id):
        raise HTTPException(409, f"같은 Agent 보고서가 이미 가져와졌습니다: {duplicate}")
    files = import_run(run_id, INPUT / "agent", INPUT / "gateway", RUNS, INPUT / "agent-runs")
    loader.invalidate_listing()
    root = RUNS / run_id
    link = None
    if chosen:
        link = _link_run_environment(root, chosen, "operator_choice")
    elif (hint := environment_link.recorded_environment_id(root)) and store.get_environment(hint):
        # The Agent recorded a registered environment id: that is an explicit identifier, not a guess.
        link = _link_run_environment(root, hint, "agent_run_json")
    result = {"run_id": run_id, "files": sum(map(len, files.values())), "environment": link}
    if link is None:
        result["environment_candidates"] = _environment_link_state(root)
    return result


@app.get("/api/runs/{run_id}/orchestration")
def run_orchestration(run_id: str):
    """Workers, intents, dependencies, completion and termination of this Run, as stored (never estimated)."""
    return orchestration_view.build(directory(run_id))


@app.get("/api/runs/{run_id}/policy-trace")
def run_policy_trace(run_id: str):
    """Policy decisions on this Run's actions and its Safe Proof steps, as stored (a refused action is recorded when the Run ends)."""
    from console.backend.runs import policy_trace
    return policy_trace.build(directory(run_id))


# Kinds worth a person's attention across every Run: scope/impact/other policy refusals, what a person was or is asked to
# decide, and an instruction the Strategy Agent itself turned down as outside scope. Left out: actions that simply ran
# (policy_trace never includes those) and "duplicate_removed", a reservation outcome, never a policy decision.
_POLICY_DECISION_KINDS = {"scope_blocked", "impact_blocked", "policy_denied", "awaiting_approval", "approval_decided", "scope_instruction_refused"}


@app.get("/api/policy-decisions")
def policy_decisions(limit: int = Query(100, ge=1, le=500), scanned: int = Query(150, ge=1, le=500)):
    """Every scope/impact/approval decision made on any Run's actions, newest first — one place to audit what got blocked,
    what waited for a person, and what an instruction was refused for, without opening each Run. Reads each Run's own
    policy trace (see run_policy_trace); nothing is stored twice. `scanned` bounds how many of the newest Run folders are
    read, since a decision has no index of its own to query directly."""
    from console.backend.runs import policy_trace
    rows: list[dict] = []
    for root in loader.dirs()[:scanned]:
        try:
            trace = policy_trace.build(root)
        except Exception:
            continue
        if not trace.get("available"):
            continue
        items = [item for item in trace.get("items", []) if item.get("kind") in _POLICY_DECISION_KINDS]
        if not items:
            continue
        run_row = summary(root)
        for item in items:
            rows.append({**item, "run_id": root.name, "run_scenario": run_row.get("scenario"), "run_environment": run_row.get("environment"),
                         "at": item.get("decided_at") or item.get("created_at") or run_row.get("started_at")})
    rows.sort(key=lambda row: row.get("at") or "", reverse=True)
    return rows[:limit]


@app.get("/api/runs/{run_id}/contract")
def run_contract(run_id: str):
    """The contract this Run was started under (target, scope, objectives, limits, model, the approved RoE's snapshot), as written at start."""
    from console.backend.runs import applied_contract
    return applied_contract.build(directory(run_id))


@app.get("/api/runs/{run_id}/environment-link")
def run_environment_link(run_id: str):
    return _environment_link_state(directory(run_id))


@app.put("/api/runs/{run_id}/environment-link")
def set_run_environment_link(run_id: str, body: RunEnvironmentChoice):
    root = directory(run_id)
    environment_id = (body.environment_id or "").strip()
    if not environment_id:
        raise HTTPException(422, "environment_id가 필요합니다.")
    _registered_environment(environment_id)
    config = _read(root / "config.json", {}) or {}
    if config.get("environment") and config["environment"] != environment_id:
        raise HTTPException(409, "이 Run은 이미 다른 환경에서 실행되었습니다.")
    _link_run_environment(root, environment_id, "operator_choice")
    return _environment_link_state(root)


def directory(run_id):
    root = RUNS / run_id
    if not RUN_ID.fullmatch(run_id) or not root.is_dir():
        raise HTTPException(404, "실행 기록을 찾을 수 없습니다.")
    return root


def local_web_review(run_id):
    return RUN_ID.fullmatch(run_id) and (RUNS / run_id / "web-review.json").is_file()


def coordinator_run(run_id):
    return coordinator_client is not None and not local_web_review(run_id)


def summary(root):
    try:
        analysis_size(root)
    except HTTPException:
        return {"run_id":root.name, "status":"unknown", "scenario":None, "environment":None,
                "analysis_limited":True}
    value = loader.load_summary(root).model_dump()
    if (not (root / "result.json").exists() and value.get("attempted_actions") is None
            and not _manifest_paths(root).get("result")
            and value.get("status") not in {"running", "queued", "draft", "stopping"}):
        value["status"] = "unknown"
    return reviewed_summary(value)


def stored_review(run_id):
    with store._connect() as db:
        row = db.execute("SELECT * FROM assessment_reviews WHERE run_id = ?", (run_id,)).fetchone()
    return dict(row) if row else None


def reviewed_summary(value):
    if notice := customer_report.simulation_notice(value):
        value = {**value, "execution_notice": notice}
    assessment = value.get("assessment")
    if isinstance(assessment, dict) and (review := stored_review(value.get("run_id"))):
        return {**value, "assessment": {**assessment, "review_status": review["status"],
                "review_note": review["note"], "reviewed_at": review["reviewed_at"],
                "reviewed_by": review["reviewed_by"]}}
    return value


def analysis_size(root):
    paths = _manifest_paths(root)
    limits = {"events":"events.jsonl", "lifecycle":"lifecycle.jsonl", "result":"result.json", "config":"config.json"}
    if any(p.is_file() and p.stat().st_size > 32 * 1024 * 1024 for k,n in limits.items()
           for p in [paths.get(k, root / n)]):
        raise HTTPException(413, "대화형 분석 크기를 초과했습니다. 보관된 원본은 다운로드할 수 있습니다.")


def _cache_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def materialize_remote_run(run_id: str, detail: dict | None = None):
    """Cache Coordinator state in the normal product Run layout.

    Coordinator remains the source of truth. This cache only lets the
    existing report, integrity and evidence screens read a live Run locally.
    """
    if not coordinator_client:
        return None
    if not RUN_ID.fullmatch(run_id):
        raise HTTPException(400, "invalid run id")
    with remote_materialize_lock:
        detail = detail or orchestrator.run_detail(run_id)
        remote_run = detail.get("run") if isinstance(detail, dict) else None
        if not isinstance(remote_run, dict):
            return None
        if remote_run.get("run_id") != run_id:
            raise HTTPException(502, "Coordinator returned a different run")
        root = RUNS / run_id
        if root.is_dir() and not (_read(root / "config.json", {}) or {}).get("execution_mode") == "coordinator":
            raise HTTPException(409, "local archive already exists for this run")
        previous = _read(root / ".inventory.json", {}) or {}
        (root / "agent").mkdir(parents=True, exist_ok=True)
        (root / "gateway-export").mkdir(parents=True, exist_ok=True)
        request = dict(remote_run.get("request") or {})
        request.pop("provider_api_key", None)
        result = remote_run.get("result") or {}
        current = detail.get("summary") or {}
        started_at = remote_run.get("created_at") or current.get("started_at")
        _cache_json(root / "config.json", {**request, "run_id": run_id, "started_at": started_at, "execution_mode": "coordinator"})
        _cache_json(root / "result.json", {**result, "status": result.get("status") or current.get("status"), "finished_at": result.get("finished_at") or current.get("finished_at")})
        _cache_json(root / "status.json", {"run_id": run_id, "scenario": request.get("scenario"), "started_at": started_at, "updated_at": current.get("finished_at") or started_at, "state": current.get("status") or remote_run.get("status"), "execution": {"status": current.get("status") or remote_run.get("status")}, "agent": {"current_step": current.get("steps") or 0, "max_steps": request.get("max_steps")}})
        try:
            records = (orchestrator.logs(run_id, 0, 1000).get("records") or [])
        except CoordinatorError:
            records = []
        (root / "lifecycle.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in records if isinstance(row, dict)), encoding="utf-8")
        try:
            agent_rows = orchestrator.agent_events(run_id)
        except CoordinatorError:
            agent_rows = []
        if isinstance(agent_rows, dict):
            agent_rows = [item.get("record") for item in agent_rows.get("records", []) if isinstance(item, dict)]
        (root / "agent" / "events.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in agent_rows), encoding="utf-8")
        try:
            browser_rows = orchestrator.browser_events(run_id)
        except CoordinatorError:
            browser_rows = []
        if isinstance(browser_rows, dict):
            browser_rows = [item.get("record") for item in browser_rows.get("records", []) if isinstance(item, dict)]
        (root / "events.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in browser_rows), encoding="utf-8")
        evidence = result.get("evidence") or {}
        gateway = previous.get("gateway", {})
        check = "unknown"
        try:
            gateway = cache_gateway_export(run_id, evidence, gateway_source(INPUT / "gateway", run_id), root, gateway, coordinator_client.gateway_artifact)
        except CoordinatorError:
            check = "unknown"
        except ValueError:
            check = "failed"
        if evidence and (not isinstance(evidence, dict) or evidence.get("run_id") != run_id):
            check = "failed"
        elif gateway and _read(root / "gateway-export/manifest.json", {}) != evidence.get("manifest"):
            check = "failed"
        _cache_json(root / ".gateway-check.json", {"status": check})
        inventory = {"agent": {}, "gateway": gateway}
        for path in root.rglob("*"):
            if not path.is_file() or path.name in {".inventory.json", ".gateway-check.json"} or "gateway-export" in path.parts:
                continue
            rel = path.relative_to(root).as_posix()
            inventory["agent"][rel] = {"sha256": sha(path), "bytes": path.stat().st_size}
        _cache_json(root / ".inventory.json", inventory)
        loader._dirs = None
        return root


scenario_catalog = {
    row["id"]: row for row in json.loads(
        (BASE / "scenarios" / "web_common_catalog.json").read_text(encoding="utf-8")
    )
}


def _published_catalog_row(scenario_id: str, document: dict) -> dict:
    """Adapt a builder document to the same read contract as built-in scenarios."""
    steps = document.get("steps") if isinstance(document.get("steps"), list) else []
    techniques = [str(step.get("technique_id")) for step in steps if isinstance(step, dict) and step.get("technique_id")]
    return {
        "id": scenario_id,
        "title": str(document.get("title") or scenario_id),
        "cwe_ids": [],
        "technique_id": techniques[0] if techniques else "",
        "detail": {
            "category": "custom",
            "capability_mode": "custom",
            "purpose": str(document.get("objective") or ""),
            "entrypoint": "",
            "evidence": [document.get("reach_criteria")] if document.get("reach_criteria") else [],
            "stages": [{
                "id": str(step.get("id") or index + 1),
                "success_condition": step.get("observation") or step.get("description"),
                "on_success": None, "on_failure": None, "on_out_of_scope": None,
            } for index, step in enumerate(steps) if isinstance(step, dict)],
            "actions": [], "targets": [], "forbidden": [], "tools": [], "limits": {}, "stop_conditions": [], "cleanup": None,
        },
    }


with store._connect() as db:
    published_scenario_rows = db.execute("SELECT id, document_json FROM published_scenarios").fetchall()
for published in published_scenario_rows:
    scenario_catalog[published["id"]] = _published_catalog_row(published["id"], json.loads(published["document_json"]))
scenario_taxonomy = ScenarioTaxonomy(BASE / "backend" / "data" / "scenario_taxonomy.json")


@app.get("/api/meta/scenarios")
def catalog_scenarios(environment: str | None = None):
    # Catalog scenarios are reusable capability templates. A registered target
    # name such as "주스샵" is not the catalog environment kind ("web").
    return [
        {**row, "name": row["id"], "summary": row["title"], "description": row["title"]}
        for row in scenario_catalog.values()
    ]


@app.get("/api/scenarios")
def catalog_scenarios_compat(environment: str | None = None):
    return catalog_scenarios(environment)


@app.get("/api/scenarios/{scenario_id}")
@app.get("/api/scenarios/{scenario_id}/definition")
def catalog_scenario(scenario_id: str):
    row = scenario_catalog.get(scenario_id)
    if row is None:
        raise HTTPException(404, "시나리오를 찾을 수 없습니다.")
    detail = row.get("detail") or {}
    stages = [
        {"id": stage["id"], "success_condition": stage.get("success_condition"),
         "on_success": stage.get("on_success"), "on_failure": stage.get("on_failure"),
         "on_out_of_scope": stage.get("on_out_of_scope")}
        for stage in detail.get("stages", [])
    ]
    return {
        **row,
        "document": {
            "title": row["title"],
            "category": detail.get("category"),
            "capability_mode": detail.get("capability_mode"),
            "test_objective": detail.get("purpose"),
            "start_state": {"entrypoint": detail.get("entrypoint")},
            "goal": {"description": detail.get("purpose"), "evidence_required": detail.get("evidence", [])},
            "task_modules": {"flow": {"stages": stages}},
        },
        "policy_document": {
            "enforcement_status": "시나리오 카탈로그에 등록된 기본 규칙 (실제 Run에서는 환경의 RoE가 함께 적용됩니다)",
            "allowed": {"actions": detail.get("actions", []), "targets": detail.get("targets", [])},
            "forbidden": {"behaviors": detail.get("forbidden", [])},
            "scope": {},
            "roe": {"tool_authorization": {"authorized_tools": detail.get("tools", [])}},
            "limits": detail.get("limits", {}),
            "stop_conditions": detail.get("stop_conditions", []),
        },
        "oracle_document": {"cleanup": detail.get("cleanup")},
        "taxonomy": {"cwe": scenario_taxonomy.for_cwes(row["cwe_ids"])},
    }


@app.get("/api/meta/techniques")
def catalog_techniques():
    ids = sorted({row["technique_id"] for row in scenario_catalog.values() if row["technique_id"]})
    return [{"id": key, "label": key.replace("-", " ").title(), "description": "", "variants": []}
            for key in ids]


@app.get("/api/scenario-drafts")
def catalog_drafts(environment_id: str | None = Query(None)):
    if not environment_id:
        return []
    with store._connect() as db:
        rows = db.execute(
            "SELECT * FROM scenario_builder_drafts WHERE environment_id=? OR ?='__all__' ORDER BY updated_at DESC",
            (environment_id, environment_id),
        ).fetchall()
    return [{"id": row["id"], "environment_id": row["environment_id"],
             "document": json.loads(row["document_json"]), "created_at": row["created_at"],
             "updated_at": row["updated_at"]} for row in rows]


def _scenario_draft(row):
    return {"id": row["id"], "environment_id": row["environment_id"],
            "document": json.loads(row["document_json"]), "created_at": row["created_at"],
            "updated_at": row["updated_at"]}


class ScenarioDraftWrite(BaseModel):
    environment_id: str = Field(min_length=1, max_length=200)
    document: dict


@app.get("/api/scenario-drafts/{draft_id}")
def scenario_draft(draft_id: str):
    with store._connect() as db:
        row = db.execute("SELECT * FROM scenario_builder_drafts WHERE id=?", (draft_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Scenario draft not found")
    return _scenario_draft(row)


@app.put("/api/scenario-drafts/{draft_id}")
def save_scenario_draft(draft_id: str, body: ScenarioDraftWrite):
    """Persist the draft shape the scenario builder sends without discarding new step fields."""
    now = datetime.now(timezone.utc).isoformat()
    with store._connect() as db:
        previous = db.execute("SELECT created_at FROM scenario_builder_drafts WHERE id=?", (draft_id,)).fetchone()
        created_at = previous["created_at"] if previous else now
        db.execute(
            "INSERT OR REPLACE INTO scenario_builder_drafts (id, environment_id, document_json, created_at, updated_at) VALUES (?,?,?,?,?)",
            (draft_id, body.environment_id, json.dumps(body.document, ensure_ascii=False), created_at, now),
        )
        row = db.execute("SELECT * FROM scenario_builder_drafts WHERE id=?", (draft_id,)).fetchone()
    return _scenario_draft(row)


@app.post("/api/scenario-drafts/{draft_id}/publish")
def publish_scenario_draft(draft_id: str):
    with store._connect() as db:
        draft = db.execute("SELECT * FROM scenario_builder_drafts WHERE id=?", (draft_id,)).fetchone()
        if draft is None:
            raise HTTPException(404, "Scenario draft not found")
        document = json.loads(draft["document_json"])
        now = datetime.now(timezone.utc).isoformat()
        db.execute("INSERT OR REPLACE INTO published_scenarios (id, document_json, published_at) VALUES (?,?,?)",
                   (draft_id, json.dumps(document, ensure_ascii=False), now))
    scenario_catalog[draft_id] = _published_catalog_row(draft_id, document)
    return {"id": draft_id, "published_at": now}


@app.get("/api/run-presets")
def list_run_presets():
    with store._connect() as db:
        rows = db.execute("SELECT name, snapshot_json, updated_at FROM run_presets ORDER BY updated_at DESC, name").fetchall()
    return {"presets": [{"name": row["name"], "snapshot": json.loads(row["snapshot_json"]), "updated_at": row["updated_at"]} for row in rows]}


@app.put("/api/run-presets/{name}")
def save_run_preset(name: str, snapshot: dict):
    label = name.strip()
    if not label:
        raise HTTPException(422, "Preset name is required")
    now = datetime.now(timezone.utc).isoformat()
    with store._connect() as db:
        db.execute("INSERT OR REPLACE INTO run_presets (name, snapshot_json, updated_at) VALUES (?,?,?)",
                   (label, json.dumps(snapshot, ensure_ascii=False), now))
    return {"name": label, "snapshot": snapshot, "updated_at": now}


@app.delete("/api/run-presets/{name}", status_code=204)
def delete_run_preset(name: str):
    with store._connect() as db:
        db.execute("DELETE FROM run_presets WHERE name=?", (name,))
    return Response(status_code=204)


@app.get("/api/runs/batch")
def active_batch_jobs():
    return {"job_ids": orchestrator.active_job_ids() if orchestrator else []}


def _prepare_run_payload(config: RunConfig, *, draft: bool = False) -> dict:
    """What start_batch and the draft endpoint both need resolved before the orchestrator ever sees the request: the
    provider key (never returned to the browser or written to the run directory as plain text) and the RoE filter text."""
    if not draft and config.mobile is None and not config.model.strip():
        raise HTTPException(422, "모델을 선택하세요")
    payload = config.model_dump(mode="json", exclude_none=True)
    # RunConfig's own validator fills a URL-less request's ad-hoc assets with the literal placeholder "target"
    # (see _scenario_or_adhoc), on the assumption that the caller already resolved an environment name to its
    # address — true for the Console UI (quickRunModel.draftRequest always sends target_url), but not for a
    # caller that only names `environment`. Left alone, that placeholder reaches the Gateway as a literal,
    # unroutable hostname and every request in the Run fails closed with no evidence at all. Resolve it here,
    # once, for every caller instead of each one separately.
    if (
        payload.get("environment")
        and not any(payload.get(key) for key in ("target_url", "target", "upstream", "target_id"))
        and (payload.get("adhoc") or {}).get("assets") == ["target"]
    ):
        env_row = store.get_environment(str(payload["environment"]))
        if not env_row or not env_row.get("base_url"):
            raise HTTPException(422, f"환경 '{payload['environment']}'의 주소를 확인할 수 없습니다.")
        payload["target_url"] = env_row["base_url"]
        payload.pop("adhoc", None)
    if config.provider_api_key is not None:
        payload["provider_api_key"] = config.provider_api_key.get_secret_value()
    else:
        saved = saved_llm_provider_config(config.model)
        if saved:
            payload["provider_api_key"] = saved["api_key"]
            payload["provider_base_url"] = saved["base_url"]
            payload["provider"] = saved["provider"]
        else:
            row = profile_row()
            if row and row["model"] == config.model and row["secret"]:
                payload["provider_api_key"] = cipher.decrypt(row["secret"]).decode()
                payload["provider_base_url"] = row["endpoint"]
                payload["provider"] = row["provider"]
            elif config.provider == "ollama" and os.environ.get("OLLAMA_API_KEY"):
                payload["provider_api_key"] = os.environ["OLLAMA_API_KEY"]
                payload["provider_base_url"] = os.environ.get("OLLAMA_BASE_URL", "https://ollama.com")
    # The console's RoE decides what the agent may see of the target's responses, so it has to reach the agent's
    # response filter. Without it the agent keeps status codes only and cannot ground a finding.
    if not coordinator_client:
        selected_roe = selected_product_roe(payload.get("roe_id"))
        if selected_roe:
            if not selected_roe.get("active", True):
                raise HTTPException(409, "selected RoE is inactive")
            if selected_roe.get("status") != "approved":
                raise HTTPException(409, "selected RoE must be approved before starting a Run")
            try:
                payload["roe_policy_snapshot"] = build_roe_snapshot(selected_roe)
                roe_contract.validate_run_binding(payload["roe_policy_snapshot"], payload.get("environment"))
                snapshot = payload["roe_policy_snapshot"]
                _bind_run_scope(payload, snapshot)
                roe_contract.check_run_objectives(snapshot, payload.get("objectives"), payload.get("confirmed_objectives"))
            except PolicyContractError as exc:
                raise HTTPException(409, str(exc)) from exc
            _apply_roe_defaults(payload, snapshot)
            payload["roe_filter_text"] = product_roe_filter_text(selected_roe)
        elif (text := active_roe_filter_text(payload.get("roe_tier"))):
            payload["roe_filter_text"] = text
    return payload


def _gateway_unreachable_detail() -> str:
    """Every Run needs a Gateway session before the Agent starts; say why the start failed.

    An unreachable controller used to escape as a bare 500 ("Request failed (500)" in the UI)
    even though the request was fine - the dev stack simply had no gateway-controller
    container next to the Console.
    """
    url = os.environ.get("TEMPERA_GATEWAY_CONTROLLER_URL") or "TEMPERA_GATEWAY_CONTROLLER_URL is unset"
    return (
        f"Gateway Controller에 연결할 수 없습니다 ({url}). 독립 관측 서비스가 실행 중인지 확인하세요. "
        "개발 스택에서는 scripts\\dev.ps1이 console과 gateway-controller를 함께 기동합니다."
    )


@app.post("/api/runs/batch", status_code=202)
def start_batch(config: RunConfig, request: Request):
    if not orchestrator:
        raise HTTPException(409, "This Console is in archive mode")
    if config.mobile is not None and not is_locally_enrolled(config.mobile.device_ref, config.mobile.package_name):
        raise HTTPException(422, "승인되지 않은 Android 기기 또는 앱입니다. 등록된 기기와 승인된 앱만 점검할 수 있습니다.")
    payload = _prepare_run_payload(config)
    idempotency_key = request.headers.get("idempotency-key") or str(uuid.uuid4())
    try:
        return orchestrator.start(payload, idempotency_key=idempotency_key)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 429:
            raise HTTPException(409, "다른 Run이 Gateway 세션을 사용 중입니다(일시정지한 Run 포함). 그 Run을 종료한 뒤 다시 시작하세요.") from None
        raise
    except httpx.RequestError:
        raise HTTPException(503, _gateway_unreachable_detail()) from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/api/runs/objective-presets")
def objective_presets():
    """The objective presets a Run can name (`objectives[].preset`) and the Coverage each one stands for, as the server will apply them."""
    from console.backend.runs.coverage_config import PRESETS
    return [{"id": key, "coverage": list(items)} for key, items in PRESETS.items()]


@app.post("/api/runs/contract-preview")
def run_contract_preview(config: RunConfig):
    """The Run contract a start with this request would write, without starting anything: the same RoE binding and the same agent
    config LocalOrchestrator builds, with every secret left out. A request a start would refuse is refused here with the same reason."""
    import tempfile
    if not isinstance(orchestrator, LocalOrchestrator):
        raise HTTPException(409, "시작 전 확인은 로컬 실행 모드에서만 지원됩니다")
    payload = _prepare_run_payload(config)
    key_provided = bool(payload.get("provider_api_key"))
    if not key_provided:
        payload["provider_api_key"] = "preview-only"      # lets the rest be checked; never returned, never stored
    with tempfile.TemporaryDirectory() as tmp:
        try:
            saved, _key = orchestrator._build_config(Path(tmp) / "preview", payload)
        except ValueError as exc:
            if not key_provided and "API key is required" in str(exc):
                raise HTTPException(422, "선택한 모델의 API 키가 없습니다") from None
            raise HTTPException(422, str(exc)) from None
    cfg = saved["_config"]
    snapshot = payload.get("roe_policy_snapshot")
    roe = None
    if snapshot:
        compiled = snapshot.get("compiled_policy") or {}
        roe = {"id": snapshot.get("policy_id"), "version": snapshot.get("policy_version"), "policy_hash": snapshot.get("policy_hash"),
               "impact_policy": roe_contract.describe_impact_policy(compiled.get("impact_policy")),
               "effective_roe": snapshot.get("effective_roe")}
    mobile = cfg.get("mobile") if isinstance(cfg.get("mobile"), dict) else None
    return {
        "target": cfg.get("target", {}).get("url") if not mobile else None,
        "mobile": mobile,
        "environment": cfg.get("environment_id"),
        "scope": {"include": cfg.get("scope", {}).get("operator_include_urls", []), "exclude": cfg.get("scope", {}).get("operator_exclude_urls", []),
                  "forbidden": cfg.get("scope", {}).get("operator_forbidden", [])},
        "goal": {"goals": cfg["goal"].get("goals", []), "objectives": cfg["goal"].get("objectives", [])},
        "runtime": {key: cfg["runtime"].get(key) for key in ("max_steps", "unbounded_steps", "worker_count", "max_run_seconds")},
        "model": ({"provider": cfg["planner"]["provider"], "model": cfg["planner"]["model"], "api_key": "provided" if key_provided else "missing"}
                  if not mobile else None),
        "budgets": {key: cfg.get(key) for key in ("run_token_budget", "max_tokens", "temperature", "seed")},
        "approval": {"mode": payload.get("approval_mode", "auto"), "aitl": cfg["approval"]["aitl"]},
        "roe": roe, "roe_tier": None if roe else payload.get("roe_tier"),
        "verification": cfg.get("verification"),
    }


@app.post("/api/runs/draft", status_code=202)
def start_draft(config: RunConfig):
    """빠른 Run: reserve a Run for its environment and model, but do not start the agent yet. Its own live page already
    has a working composer ("에이전트에게 지시") once a Run is running; for a draft, the first message sent there (see
    add_run_prompt) is what actually starts it, so no separate "describe your goal" screen needs to be built or kept
    visually in sync with that live page by hand."""
    if not orchestrator:
        raise HTTPException(409, "This Console is in archive mode")
    if not isinstance(orchestrator, LocalOrchestrator):
        raise HTTPException(409, "빠른 Run은 로컬 실행 모드에서만 지원됩니다")
    try:
        return orchestrator.start_draft(_prepare_run_payload(config, draft=True))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class RunPrompt(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    auto_resume: bool = True


def _usable_model() -> tuple[str, str] | None:
    """(model, provider) of the active model when it has a key, else any saved model that has one."""
    row = profile_row()
    if row and (row["secret"] or saved_llm_provider_config(row["model"])):
        return row["model"], row["provider"]
    with store._connect() as db:
        saved = db.execute("SELECT model, provider FROM llm_providers WHERE secret IS NOT NULL AND secret != '' ORDER BY created_at DESC").fetchone()
    return (saved["model"], saved["provider"]) if saved else None


_TARGET_IN_MESSAGE = re.compile(r"https?://[^\s<>\"'`)\]]+|(?<![\w@/.-])(?:localhost|\d{1,3}(?:\.\d{1,3}){3}|(?:[a-z0-9-]+\.)+[a-z]{2,})(?::\d{1,5})?(?:/[^\s<>\"'`)\]]*)?", re.IGNORECASE)


def _complete_draft_from_message(local: LocalOrchestrator, run_id: str, content: str) -> None:
    """A draft reserved with nothing chosen takes its target from the first message: the link in it is registered as an
    environment (like the Environments page would) and the Run is bound to it, with the active model if none was picked."""
    root = directory(run_id)
    try:
        public = json.loads((root / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    missing = public.get("draft_missing") or []
    if "대상 주소" not in missing:
        return
    found = _TARGET_IN_MESSAGE.search(content)
    if not found:
        return
    try:
        url = address(found.group(0).rstrip(".,;:!?"), bare=True)
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        existing = next((env for env in store.list_environments() if str(env.get("base_url") or "").rstrip("/") == origin), None)
        if existing:
            environment = existing["name"]
        else:
            base = re.sub(r"[^A-Za-z0-9._-]+", "-", parts.netloc).strip("-.") or "target"
            environment, number = base, 1
            values = {"name": environment, "base_url": origin, "description": "첫 지시의 링크에서 자동 등록", "excluded_hosts": [], "tenant": None, "asset_type": "web-app", "tags": [], "stage": "lab"}
            validate_scope(values)
            while store.add_environment(**values) is None:
                number += 1
                environment = f"{base}-{number}"
                values["name"] = environment
        fields = {"environment": environment, "target_url": url, "target_mode": "managed", "run_profile": "assessment",
                  "approval_mode": "auto", "planner_mode": "single", "autonomous_unbounded": True, "parallel_workers": 4}
        if "모델" in missing:
            usable = _usable_model()
            if usable:
                fields.update(model=usable[0], provider=usable[1])
        else:
            fields.update(model=public.get("model") or "", provider=public.get("provider"))
        local.complete_draft(run_id, _prepare_run_payload(RunConfig(**fields), draft=True))
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/runs/{run_id}/prompts")
def add_run_prompt(run_id: str, body: RunPrompt):
    local = local_control(run_id)
    if not local:
        raise HTTPException(404, "이 Run에는 추가 지시를 보낼 수 없습니다")
    try:
        _complete_draft_from_message(local, run_id, body.content)
        result = local.add_prompt(run_id, body.content, auto_resume=body.auto_resume)
        if "instruction_id" in result:
            store.add_audit("local-console", "instruction." + result["status"], "run", run_id,
                            detail={"instruction_id": result["instruction_id"], "reason": result.get("reason")})
        return result
    except KeyError:
        raise HTTPException(404, "run not found") from None
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None


def _bind_run_scope(payload: dict, snapshot: dict) -> None:
    """Decide the scope an approved-RoE Run runs with, from the RoE and the registered environment, and write it into the request.

    A Run that omits its URL takes the environment's address; a Run that names URLs may only narrow the approved scope. The result reaches
    the Agent as `scope_include`/`scope_exclude`, which its ScopeGuard enforces on every action."""
    explicit = next((payload[key] for key in ("target_url", "target", "upstream")
                     if isinstance(payload.get(key), str) and payload[key].strip()), None)
    environment_name = payload.get("environment") or snapshot.get("environment_id")
    environment = store.get_environment(str(environment_name)) if environment_name else None
    decided = roe_contract.resolve_run_scope(
        snapshot, target=explicit, includes=payload.get("scope_include"), excludes=payload.get("scope_exclude"),
        environment_url=(environment or {}).get("base_url"))
    if explicit is None:
        payload["target_url"] = decided["target"]
        # RunConfig fills a URL-less Run's ad-hoc assets with the placeholder "target"; the decided address replaces it.
        adhoc = payload.get("adhoc")
        if isinstance(adhoc, dict) and adhoc.get("assets") in (["target"], [payload.get("target_id")]):
            adhoc["assets"] = [decided["target"]]
    payload["scope_include"] = decided["scope_include"]
    payload["scope_exclude"] = decided["scope_exclude"]


def _apply_roe_defaults(payload: dict, snapshot: dict) -> None:
    """What the approved RoE contributes to a Run request: its testing areas as objectives (when the Run names none), the areas it
    excludes as prohibitions, and its request-rate ceiling (the stricter of the two when the Run also sets one)."""
    objectives, excluded = roe_contract.run_objectives(snapshot)
    if objectives and not payload.get("objectives"):
        payload["objectives"] = objectives
    elif payload.get("objectives"):
        payload["objectives"] = roe_contract.with_area_coverage(snapshot, payload["objectives"])
    if excluded:
        payload["excluded_actions"] = list(dict.fromkeys([*(payload.get("excluded_actions") or []), *excluded]))
    ceiling = roe_contract.run_rate_limit(snapshot)
    if ceiling is not None:
        requested = payload.get("max_requests_per_second")
        payload["max_requests_per_second"] = min(ceiling, requested) if requested else ceiling
    workers = roe_contract.run_concurrency(snapshot)
    if workers is not None:
        payload["parallel_workers"] = min(workers, int(payload.get("parallel_workers") or 1))


def selected_product_roe(roe_id: int | None) -> dict | None:
    if roe_id is None:
        return None
    with store._connect() as db:
        row = db.execute("SELECT value FROM app_settings WHERE key='product_roe_agreements'").fetchone()
    records = json.loads(row[0]) if row else []
    return next((item for item in records if int(item.get("id", 0)) == int(roe_id)), None)


def product_roe_filter_text(roe: dict) -> str:
    rules = roe.get("rules") or {}
    forbidden = rules.get("data_policy", {}).get("forbidden_resources") or rules.get("forbidden_resources") or []
    lines = [f"# Response observation ROE: {roe.get('label') or 'custom'}", "", "## Allowed", "- Observe HTTP status, headers, paths, field names, and vulnerability evidence.", "", "## Forbidden", "- Do not retain credentials, tokens, API keys, or personal data values."]
    lines.extend(f"- Do not retain {item} values." for item in forbidden)
    return "\n".join(lines) + "\n"


def active_roe_filter_text(tier_id: str | None) -> str | None:
    """The filter document of the requested RoE tier, else the console's active tier; None when there is no such tier."""
    from console.backend.roe import filter_document

    tiers = json.loads((BASE / "backend" / "data" / "roe_tiers.json").read_bytes())["tiers"]
    if not tier_id:
        with store._connect() as db:
            row = db.execute("SELECT value FROM app_settings WHERE key='active_roe_tier'").fetchone()
        tier_id = row[0] if row else next(iter(tiers), None)
    tier = tiers.get(tier_id or "")
    return filter_document.render(tier_id, tier) if tier else None


@app.get("/api/runs/batch/{job_id}")
def batch_status(job_id: str):
    if not orchestrator:
        raise HTTPException(404, "batch not found")
    try:
        return orchestrator.status(job_id)
    except KeyError as exc:
        raise HTTPException(404, "batch not found") from exc


@app.post("/api/runs/batch/{job_id}/stop")
def stop_batch(job_id: str):
    if not orchestrator:
        raise HTTPException(404, "batch not found")
    try:
        result = orchestrator.stop(job_id)
    except KeyError as exc:
        raise HTTPException(404, "batch not found") from exc
    store.add_audit("local-console", "run.stop", "run", job_id, detail={})
    return result


@app.post("/api/runs/{run_id}/stop")
def stop_run(run_id: str):
    """The Run list's stop action. The UI addresses a Run by its run id here (the batch route above takes a job id);
    for a local Run the two are the same, so this ends it the same way."""
    directory(run_id)
    if not orchestrator:
        raise HTTPException(404, "run not found")
    try:
        result = orchestrator.stop(run_id)
    except KeyError as exc:
        raise HTTPException(404, "run not found") from exc
    store.add_audit("local-console", "run.stop", "run", run_id, detail={})
    return result


@app.get("/api/benchmarks/workers")
def workers():
    return {"workers": []}


@app.get("/api/benchmarks/{kind}/runs")
def benchmark_runs(kind: str):
    return {"runs": []}


@app.get("/api/runs/weakness-scores")
def scores():
    return {}


def _force_remove_readonly(func, path, exc_info):
    """Windows 파일 권한 에러 해결을 위한 onerror 핸들러"""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except Exception:
        pass


@app.get("/api/runs")
def runs(response: Response, scenario: str | None = None, environment: str | None = None,
         offset: int = Query(0, ge=0), limit: int = Query(200, ge=1, le=200)):
    deleted_ids = set()
    try:
        with store._connect() as db:
            deleted_ids = {row[0] for row in db.execute("SELECT run_id FROM deleted_runs").fetchall()}
    except Exception:
        pass

    rows = [summary(p) for p in loader.dirs() if p.name not in deleted_ids]
    if coordinator_client:
        remote_rows = orchestrator.history(200)
        local_ids = {row.get("run_id") for row in rows}
        rows.extend(reviewed_summary(row) for row in remote_rows if row.get("run_id") not in local_ids and row.get("run_id") not in deleted_ids)
    # A draft Run (reserved but not yet given its first instruction) isn't a Run yet, the same way ARTEX never lists
    # an unsent draft chat as a conversation — it only appears here once its own composer actually starts it.
    rows = [r for r in rows if r.get("status") != "draft" and r.get("run_id") not in deleted_ids]
    rows = [r for r in rows if (not scenario or scenario == r["scenario"]) and (not environment or environment == r["environment"])]
    rows.sort(key=lambda row: row.get("started_at") or "", reverse=True)
    response.headers["X-Total-Count"] = str(len(rows))
    return rows[offset:offset + limit]


@app.delete("/api/runs/{run_id}")
def delete_run(run_id: str):
    if coordinator_run(run_id):
        raise HTTPException(409, "원격 실행은 release 콘솔에서 삭제할 수 없습니다.")
    root = directory(run_id)
    if not root.exists():
        raise HTTPException(404, "실행을 찾을 수 없습니다.")
    local = local_control(run_id)
    if local and not local.begin_delete(run_id):
        raise HTTPException(409, "실행 중이거나 이미 삭제 중인 Run입니다.")
    try:
        current = summary(root)
        if current.get("status") in {"running", "queued", "pending", "starting", "stopping"}:
            raise HTTPException(409, "실행 중인 Run은 먼저 종료해야 합니다.")

        # 1. DB 연관 테이블 일괄 트랜잭션 정리 (Cascade Delete)
        with store._connect() as db:
            now_iso = datetime.now(timezone.utc).isoformat()
            db.execute("INSERT OR REPLACE INTO deleted_runs(run_id, deleted_at) VALUES(?, ?)", (run_id, now_iso))

            # 분석, 리포트, 취약점, 평가 등 모든 연관 데이터 원자적 삭제
            related_tables = [
                ("assessment_reviews", "run_id"),
                ("weakness_poc", "run_id"),
                ("weakness_reviews", "run_id"),
                ("run_memory_index_status", "run_id"),
                ("run_memory_curation_status", "run_id"),
                ("run_roe_judgements", "run_id"),
                ("run_wrapups", "run_id"),
                ("memory_injection_runs", "run_id"),
                ("run_labels", "run_id"),
                ("run_auto_review", "run_id"),
                ("run_stops", "run_id"),
                ("run_reports", "run_id"),
                ("run_report_versions", "run_id"),
                ("patch_runs", "run_id"),
                ("report_library", "source_run"),
                ("retests", "retest_run_id"),
            ]
            for table, col in related_tables:
                try:
                    db.execute(f"DELETE FROM {table} WHERE {col}=?", (run_id,))
                except sqlite3.OperationalError:
                    pass
            db.commit()

        # 2. 파일시스템 삭제 (Windows 파일 잠금 재시도 처리)
        for attempt in range(3):
            try:
                shutil.rmtree(root, onerror=_force_remove_readonly)
                break
            except Exception:
                if attempt == 2:
                    temp_trash = root.parent / f".trash_{run_id}_{int(time.time())}"
                    try:
                        root.rename(temp_trash)
                    except Exception:
                        pass
                time.sleep(0.1)

        # 3. 인메모리 캐시 즉각 무효화
        loader.invalidate_listing()
        if hasattr(loader, "_summaries") and isinstance(loader._summaries, dict):
            loader._summaries.pop(root, None)
        if hasattr(loader, "index") and loader.index is not None:
            try:
                loader.index.prune({p.name for p in loader.dirs()})
            except Exception:
                pass

        return {"run_id": run_id, "deleted": True}
    finally:
        if local:
            local.end_delete(run_id)


@app.get("/api/runs/{run_id}/summary")
def run_summary(run_id: str):
    """What LiveRunPage, DraftModelPicker and useRuns poll while a Run is reserved or starting: the same summary the Run
    detail route returns, without its conversation (none of those callers read it, and it is one more file read to build)."""
    return summary(directory(run_id))


def _operator_messages(root) -> list[dict]:
    """What the operator told the agent in this Run, in the order it was said: the message that started it and every instruction after it.
    The Run's own record keeps them (the agent's events), so they are still there after the page is reloaded or the Run has ended."""
    messages, seen = [], set()
    for index, event in enumerate(rows(root / "agent" / "events.jsonl")):
        if event.get("event") != "message" or event.get("role") != "user" or not isinstance(event.get("content"), str):
            continue
        key = (event.get("instruction_id"), event.get("content"), event.get("timestamp"))
        if key in seen:
            continue
        seen.add(key)
        messages.append({"id": str(event.get("instruction_id") or f"message-{index}"), "content": event["content"], "source": "console", "created_at": event.get("timestamp")})
    return messages


@app.get("/api/runs/{run_id}")
def run(run_id: str):
    if coordinator_run(run_id):
        detail = orchestrator.run_detail(run_id)
        remote = detail.get("summary") if isinstance(detail, dict) else None
        if remote:
            materialize_remote_run(run_id, detail)
            return reviewed_summary(remote)
    return {**summary(directory(run_id)), "conversation": _operator_messages(directory(run_id))}


@app.get("/api/runs/{run_id}/logs")
def run_logs(run_id: str, cursor: int = Query(0, ge=0), limit: int = Query(200, ge=1, le=1000)):
    if local_web_review(run_id):
        return event_page(rows(directory(run_id) / "events.jsonl"), cursor, limit)
    if coordinator_run(run_id):
        return orchestrator.logs(run_id, cursor, limit)
    root = directory(run_id)
    records = rows(root / "lifecycle.jsonl")
    mode = (_read(root / "config.json", {}) or {}).get("execution_mode", "archive")
    return {"run_id": run_id, "execution_mode": mode, "records": records[cursor:cursor + limit]}



@app.get("/api/runs/{run_id}/stream")
async def run_stream(run_id: str, request: Request):
    """Stream Coordinator lifecycle, Agent and Gateway-observer activity."""
    if coordinator_run(run_id):
        return StreamingResponse(
            coordinator_client.stream(f"/api/runs/{run_id}/stream"),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
        )

    root = directory(run_id)
    initial_state = summary(root)["status"]
    active_states = {"draft", "running", "queued", "pending", "starting", "stopping", "paused"}
    if initial_state not in active_states:
        status = {"run_id": run_id, "state": initial_state}
        return Response(f"event: terminal\ndata: {json.dumps(status)}\n\n", media_type="text/event-stream")

    async def local_events():
        cursor = 0
        last_state = None
        while not await request.is_disconnected():
            if not root.exists():
                break
            events = rows(agent_log(root))
            while cursor < len(events):
                payload = json.dumps(events[cursor], ensure_ascii=False)
                yield f"event: agent\ndata: {payload}\n\n"
                cursor += 1
            current_state = summary(root)["status"]
            if current_state != last_state:
                last_state = current_state
                yield f"event: status\ndata: {json.dumps({'run_id': run_id, 'state': current_state})}\n\n"
            if current_state not in active_states:
                yield f"event: terminal\ndata: {json.dumps({'run_id': run_id, 'state': current_state})}\n\n"
                break
            await asyncio.sleep(0.25)

    return StreamingResponse(
        local_events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@app.get("/api/runs/{run_id}/agent-events")
def live_agent_events(run_id: str, cursor: int | None = Query(None, ge=0), limit: int = Query(200, ge=1, le=1000), offset: int | None = Query(None, ge=0)):
    if coordinator_run(run_id):
        events = orchestrator.agent_events(run_id, cursor=cursor, limit=limit)
        if isinstance(events, dict) or (cursor is None and offset is None):
            return events
    else:
        try:
            root = directory(run_id)
            events = rows(agent_log(root))
            progress = root / "mobile-progress.jsonl"
            if progress.is_file():
                known_captures = {event.get("capture_id") for event in events if isinstance(event, dict) and event.get("capture_id")}
                for event in rows(progress):
                    if event.get("event") == "mobile_screen_capture" and event.get("capture_id") not in known_captures:
                        events.append(event)
                        known_captures.add(event.get("capture_id"))
            if not events and (native := agent_history.report(root)):
                # Finished Agent exports only carry run.json/report.json, so derive the action stream.
                events = list(agent_history.events(native))
            failure = loader.load_summary(root).error
            if failure and not any(event.get("reason") == failure for event in events):
                events.append({"event": "message", "agent_group": "auto", "role": "planner",
                               "session_id": "auto", "kind": "agent", "content": f"Run failed: {failure}",
                               "reason": failure, "error_type": "agent_failed",
                               "timestamp": (_read(root / "status.json", {}) or {}).get("updated_at")})
        except (ValueError, UnicodeError) as exc:
            raise HTTPException(422, "Agent 이벤트 형식을 확인하세요.") from exc
    if cursor is not None:
        return event_page(events, cursor, limit)
    # The native Live Run screen consumes the unpaged response as an array.
    # Keep the envelope only for the extension/paged offset contract.
    if offset is None:
        return events
    return archived_events(events, offset or 0, limit)


def browser_record(record):
    payload = (record.get("attributes") or {}).get("payload") or {}
    action = record.get("action") or payload.get("op")
    event = {k: payload[k] for k in ("op", "value", "action_box", "viewport_size", "error", "screenshot_path") if k in payload}
    event.update(seq=record.get("seq"), timestamp=record.get("timestamp"), action=action,
                 target=payload.get("target") or record.get("target"), url=payload.get("url") or record.get("target"),
                 ok=payload.get("ok", True), canary_triggered=payload.get("canary_triggered", False))
    if action == "episode_end":
        event["video"] = payload.get("video_path")
    return {key: value for key, value in event.items() if value is not None}


@app.get("/api/runs/{run_id}/browser-events")
def live_browser_events(run_id: str, cursor: int | None = Query(None, ge=0), limit: int = Query(1000, ge=1, le=1000)):
    if coordinator_run(run_id):
        events = orchestrator.browser_events(run_id, cursor=cursor, limit=limit)
    else:
        root = directory(run_id)
        native = root / "browser/events.jsonl"
        try:
            if native.is_file():
                events = [browser_record(row) for row in rows(native) if row.get("kind") == "browser"]
            else:
                events = [row for row in rows(root / "events.jsonl") if row.get("kind") not in {"agent", "http_response"}]
        except (ValueError, UnicodeError, AttributeError, TypeError) as exc:
            raise HTTPException(422, "Invalid browser event") from exc
    if cursor is None or isinstance(events, dict):
        return events
    return event_page(events, cursor, limit)


def event_page(events, cursor, limit):
    selected = events[cursor:cursor + limit]
    return {
        "records": [{"cursor": cursor + index + 1, "record": row} for index, row in enumerate(selected)],
        "cursor": cursor + len(selected),
        "has_more": cursor + len(selected) < len(events),
    }


def _browser_artifact(artifact: str) -> Path:
    path = Path(artifact)
    if path.is_absolute() or ".." in path.parts or not artifact.strip():
        raise HTTPException(400, "invalid browser artifact")
    return path


def _browser_media(run_id: str, artifact: str, request: Request):
    _browser_artifact(artifact)
    if coordinator_run(run_id):
        content, content_type, status_code, media_headers = orchestrator.browser_media(
            run_id, artifact, request.headers.get("range")
        )
        return Response(content, status_code=status_code, media_type=content_type, headers=media_headers)
    root = directory(run_id)
    browser_root = (root / "browser").resolve()
    candidate = (browser_root / Path(artifact)).resolve()
    try:
        candidate.relative_to(browser_root)
    except ValueError as exc:
        raise HTTPException(400, "invalid browser artifact") from exc
    if not candidate.is_file() or candidate.is_symlink():
        raise HTTPException(404, "browser artifact not found")
    return FileResponse(candidate)


@app.get("/api/runs/{run_id}/mobile")
def mobile_run_report(run_id: str):
    """One mobile Run's profile as a static-analysis style report; 404 for a Run that is not a mobile Run."""
    if coordinator_run(run_id):
        raise HTTPException(404, "mobile report not found")
    report = build_mobile_report(_read(directory(run_id) / "result.json", {}))
    if report is None:
        raise HTTPException(404, "mobile report not found")
    return report


_MOBILE_CAPTURE_ID = re.compile(r"^emulator-[a-f0-9]{16}$")


@app.get("/api/runs/{run_id}/mobile-media/{capture_id}.png")
def mobile_capture_media(run_id: str, capture_id: str):
    """Serve one approved emulator capture from this Run only."""
    if coordinator_run(run_id) or not _MOBILE_CAPTURE_ID.fullmatch(capture_id):
        raise HTTPException(404, "mobile capture not found")
    root = directory(run_id)
    capture_root = (root / "mobile" / "screens").resolve()
    candidate = (capture_root / f"{capture_id}.png").resolve()
    try:
        candidate.relative_to(capture_root)
    except ValueError as exc:
        raise HTTPException(400, "invalid mobile capture") from exc
    if not candidate.is_file() or candidate.is_symlink():
        raise HTTPException(404, "mobile capture not found")
    return FileResponse(candidate, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.get("/api/runs/{run_id}/browser-media/{artifact:path}")
def browser_media(run_id: str, artifact: str, request: Request):
    return _browser_media(run_id, artifact, request)


@app.get("/api/runs/{run_id}/media/{artifact:path}")
def legacy_browser_media(run_id: str, artifact: str, request: Request):
    # The released Console uses /media; the Coordinator/Agent contract uses
    # /browser-media. Keep the public Console path while forwarding the same
    # safe artifact namespace, including album/ and raw/ prefixes.
    return _browser_media(run_id, artifact, request)


@app.get("/api/runs/{run_id}/album")
def browser_album(run_id: str):
    if coordinator_run(run_id):
        return orchestrator.browser_album(run_id)
    root = directory(run_id)
    value = _read(root / "browser" / "album.json", [])
    return value if isinstance(value, list) else []


@app.get("/api/runs/{run_id}/raw-album")
def browser_raw_album(run_id: str):
    if coordinator_run(run_id):
        return orchestrator.browser_raw_album(run_id)
    root = directory(run_id)
    raw_dir = root / "browser/raw"
    if raw_dir.is_dir():
        captures = {}
        for path in sorted(raw_dir.glob("action_*_*.png")):
            match = re.fullmatch(r"action_(\d+)_(before|after)\.png", path.name)
            if match and path.is_file() and not path.is_symlink():
                action = int(match[1]) + 1
                captures.setdefault(action, {"action": action})[match[2]] = f"raw/{path.name}"
        return [captures[action] for action in sorted(captures)]
    value = _read(root / "browser" / "raw-album.json", [])
    return value if isinstance(value, list) else []


@app.get("/api/runs/{run_id}/actions")
def actions(run_id: str):
    if coordinator_run(run_id):
        materialize_remote_run(run_id)
        return [{"run_id": run_id, **row} for row in orchestrator.agent_events(run_id) + orchestrator.browser_events(run_id)]
    root = directory(run_id)
    analysis_size(root)
    action_rows = loader.load_actions(root)
    if action_rows:
        result = [row.model_dump() for row in action_rows]
        # The native action record keeps the request, while the Agent stream keeps the
        # safe, user-facing purpose. Join them here so the live cards can show the
        # same rationale after the Run has finished.
        by_action = {}
        by_target = {}
        by_action_agent = {}
        by_target_agent = {}
        for event in rows(agent_log(root)):
            if event.get("event") != "tool_call" or not isinstance(event.get("action"), dict):
                continue
            action = event["action"]
            # Who did this: the worker that owns the action (one of several when the Run runs parallel workers), falling
            # back to the agent stream's own group/role when the action carries no owner of its own.
            agent = action.get("owner") or event.get("agent_group") or event.get("role")
            agent = agent.strip() if isinstance(agent, str) and agent.strip() else None
            thought = event.get("intent") or action.get("thought") or action.get("reason")
            thought = thought if isinstance(thought, str) and thought.strip() else None
            action_id = action.get("action_id") or action.get("action_key")
            if action_id:
                if thought:
                    by_action[str(action_id)] = thought
                if agent:
                    by_action_agent[str(action_id)] = agent
            if thought or agent:
                method = str(action.get("method") or "").upper()
                for target in (action.get("url"), action.get("path"), action.get("target")):
                    if isinstance(target, str) and target:
                        if thought:
                            by_target.setdefault((method, target), []).append(thought)
                        if agent:
                            by_target_agent.setdefault((method, target), []).append(agent)
        for row in result:
            raw = row.get("raw_action") if isinstance(row.get("raw_action"), dict) else {}
            method = str(row.get("method") or raw.get("method") or "").upper()
            thought = row.get("thought") or by_action.get(str(row.get("action_id")))
            agent = by_action_agent.get(str(row.get("action_id")))
            for target in (row.get("path"), raw.get("url"), raw.get("path"), raw.get("target")):
                if (thought and agent) or not isinstance(target, str) or not target:
                    continue
                if not thought:
                    thought = (by_target.get((method, target)) or [None]).pop(0)
                if not agent:
                    agent = (by_target_agent.get((method, target)) or [None]).pop(0)
            if thought and not row.get("thought"):
                row["thought"] = thought
            if agent:
                row["agent"] = agent
        return result
    # Older local Runs only had the ARTEX-style agent stream. Keep those Runs
    # readable instead of showing a misleading empty action timeline.
    agent_events = root / "agent" / "events.jsonl"
    fallback = []
    if agent_events.is_file():
        for index, line in enumerate(agent_events.read_text(encoding="utf-8").splitlines()):
            try:
                event = json.loads(line)
            except (TypeError, ValueError):
                continue
            if event.get("event") != "tool_call":
                continue
            action = event.get("action") if isinstance(event.get("action"), dict) else {}
            agent = action.get("owner") or event.get("agent_group") or event.get("role")
            fallback.append({
                "seq": index,
                "action_id": str(action.get("action_id") or f"agent-action-{index + 1}"),
                "timestamp": event.get("timestamp"),
                "phase": "executed",
                "method": action.get("method") or "GET",
                "path": action.get("url") or action.get("path") or action.get("target"),
                "status_code": action.get("status_code") if isinstance(action.get("status_code"), int) else None,
                "raw_action": action,
                "linked_requests": [],
                **({"agent": agent.strip()} if isinstance(agent, str) and agent.strip() else {}),
            })
    return fallback


@app.get("/api/runs/{run_id}/broadcast")
def run_broadcast(run_id: str, limit: int = Query(500, ge=1, le=2000)):
    """ARTEX-style durable broadcast feed for the existing Run analysis screen.

    The feed is derived from the same persisted Agent events and HTTP actions as
    the core-path view, so the two views cannot drift or show different Runs.
    """
    current = summary(directory(run_id))
    # Call the storage path directly.  The HTTP endpoint's Query defaults are
    # FastAPI objects when invoked as a Python function, which breaks slicing.
    raw = live_agent_events(run_id, cursor=None, limit=2000, offset=None)
    if isinstance(raw, dict):
        raw = [item.get("record") for item in raw.get("records", []) if isinstance(item, dict)]
    events = [item for item in raw if isinstance(item, dict)]
    records = []
    for index, event in enumerate(events):
        kind = str(event.get("event") or event.get("type") or "message")
        action = event.get("action") if isinstance(event.get("action"), dict) else {}
        status = action.get("status_code") or action.get("status")
        if kind == "finding":
            category = "vulnerability"
        elif kind in {"tool_call", "http_request", "browser_action"}:
            category = "fact"
        elif "intent" in kind.lower() or event.get("intent"):
            category = "intent"
        elif kind in {"session_started", "goal"}:
            category = "goal"
        elif kind in {"hint", "digest"}:
            category = kind
        else:
            category = "digest"
        content = event.get("content") or event.get("detail") or event.get("reason") or kind
        if action:
            method = action.get("method") or "GET"
            target = action.get("path") or action.get("url") or action.get("target") or ""
            content = f"{method} {target}" + (f" · {status}" if status else "")
        finding = event.get("finding") if isinstance(event.get("finding"), dict) else {}
        seq = event.get("seq") if isinstance(event.get("seq"), int) else index + 1
        records.append({
            "id": event.get("event_id") or f"event-{index + 1}",
            "seq": seq,
            "timestamp": event.get("timestamp"),
            "category": category,
            "agent": event.get("agent_group") or event.get("role") or "auto",
            "status": status,
            "title": event.get("intent") or finding.get("title") or kind,
            "content": str(content),
            "action": action or None,
        })
    records.sort(key=lambda item: (item.get("timestamp") or "", item.get("seq") or 0))
    return {"run_id": run_id, "status": current.get("status"), "auto_refresh": current.get("status") in {"running", "queued", "starting", "finalizing", "stopping"}, "records": records[-limit:]}


# The live Run page polls several endpoints a few seconds apart (report, findings, evidence/links,
# gateway-evidence, roe-compliance, finding-verification); each independently recomputes the same
# directory-wide file hash (inventory), RoE evaluation (compliance) or findings view for the same run_id
# within the same tick, and a single /report call alone invokes several of these 3-4x internally. For an
# active run inventory() re-hashes every file in the run tree on every call (see below), so that duplication
# serialized concurrent requests behind redundant SHA-256 work. A couple of seconds of staleness is a
# non-issue for these read-only status views, and shorter than every poll interval that reads them.
_TTL_CACHE: dict[tuple[str, str], tuple[float, object]] = {}
_TTL_CACHE_SECONDS = 2.0
# A plain cache still lets every request that arrives before the first one finishes see a cold cache and
# redo the full computation: the live Run page's first paint fires a dozen-plus of these calls within the
# same tick, so a bare TTL cache alone left them all racing each other instead of sharing one result. One
# lock per key makes every concurrent caller but the first wait for that first one's result instead.
_TTL_CACHE_LOCKS: dict[tuple[str, str], threading.Lock] = {}
_TTL_CACHE_LOCKS_GUARD = threading.Lock()


def _ttl_cached(namespace: str, key: str, build):
    cache_key = (namespace, key)
    now = time.monotonic()
    cached = _TTL_CACHE.get(cache_key)
    if cached is not None and now - cached[0] < _TTL_CACHE_SECONDS:
        return cached[1]
    with _TTL_CACHE_LOCKS_GUARD:
        lock = _TTL_CACHE_LOCKS.setdefault(cache_key, threading.Lock())
    with lock:
        now = time.monotonic()
        cached = _TTL_CACHE.get(cache_key)
        if cached is not None and now - cached[0] < _TTL_CACHE_SECONDS:
            return cached[1]
        value = build()
        now = time.monotonic()
        _TTL_CACHE[cache_key] = (now, value)
    if len(_TTL_CACHE) > 1000:
        with _TTL_CACHE_LOCKS_GUARD:
            for stale_key, (stale_at, _) in list(_TTL_CACHE.items()):
                if now - stale_at >= _TTL_CACHE_SECONDS:
                    del _TTL_CACHE[stale_key]
                    _TTL_CACHE_LOCKS.pop(stale_key, None)
    return value


def inventory(root):
    return _ttl_cached("inventory", str(root), lambda: _inventory_build(root))


def _inventory_build(root):
    path = root / ".inventory.json"
    value = {}
    if path.is_file():
        try:
            value = json.loads(path.read_bytes())
        except (OSError, ValueError):
            value = {}
    if not isinstance(value, dict):
        value = {}

    # Local Runs write diagnostics and evidence blobs as they execute, but the
    # sealed inventory is not created until finalization. Build the same
    # sha/size catalog from the existing Run tree so the existing Artifacts tab
    # can show and download those files while a Run is live (and for older Runs
    # that never got a sealed inventory).
    status = _read(root / "status.json", {}) or {}
    if path.is_file() and status.get("state") not in {"running", "queued", "starting", "finalizing", "stopping"}:
        return value
    catalog = {"agent": {}, "gateway": {}}
    for source in catalog:
        catalog[source].update(value.get(source) or {})
    skipped_names = {".inventory.json", ".gateway-check.json", "provider.key.enc", "session-state.enc",
                     "tasks.sqlite3", "tasks.sqlite3-wal", "tasks.sqlite3-shm"}
    count = 0
    for candidate in root.rglob("*"):
        if count >= 10000:
            break
        try:
            if candidate.is_symlink() or not candidate.is_file() or candidate.name in skipped_names:
                continue
            if candidate.name.endswith(("-wal", "-shm")) or candidate.name.endswith(".sqlite3-journal"):
                continue
            relative = candidate.relative_to(root)
            resolved = candidate.resolve(strict=True)
            resolved.relative_to(root.resolve())
            if relative.parts[0] == "gateway-export":
                if len(relative.parts) > 1:
                    name = Path(*relative.parts[1:]).as_posix()
                    catalog["gateway"][name] = {"sha256": sha(candidate), "bytes": candidate.stat().st_size}
            else:
                name = relative.as_posix()
                catalog["agent"][name] = {"sha256": sha(candidate), "bytes": candidate.stat().st_size}
            count += 1
        except (OSError, ValueError):
            continue
    return catalog


def analysis_directory(run_id):
    if coordinator_run(run_id):
        materialize_remote_run(run_id)
    root = directory(run_id)
    analysis_size(root)
    return root


class ApprovalDecision(BaseModel):
    step: int = Field(ge=1)
    accept: bool


class AitlSwitch(BaseModel):
    enabled: bool


def local_control(run_id: str) -> LocalOrchestrator | None:
    """The local orchestrator when this Run is one of its own; real-time approval lives with the process that runs it."""
    root = directory(run_id)
    return orchestrator if isinstance(orchestrator, LocalOrchestrator) and root.is_dir() else None


@app.get("/api/runs/{run_id}/control")
def run_control(run_id: str):
    local = local_control(run_id)
    return local.control(run_id) if local else {"supported": False}


@app.post("/api/runs/{run_id}/pause")
def pause_run(run_id: str):
    """The composer's stop button: this Console has no way to suspend and later resume an agent subprocess, so
    "pause" holds the Run at a safe boundary and keeps everything; resume continues it. Stop is the real termination."""
    local = local_control(run_id)
    if not local:
        raise HTTPException(404, "이 Run은 중단할 수 없습니다")
    try:
        local.pause(run_id)
    except KeyError:
        raise HTTPException(404, "run not found") from None
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    store.add_audit("local-console", "run.pause", "run", run_id, detail={})
    return local.control(run_id)


@app.post("/api/runs/{run_id}/resume")
def resume_run(run_id: str):
    local = local_control(run_id)
    if not local:
        raise HTTPException(404, "이 Run은 재개할 수 없습니다")
    try:
        result = local.resume(run_id)
    except KeyError:
        raise HTTPException(404, "run not found") from None
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    store.add_audit("local-console", "run.resume", "run", run_id, detail={})
    return result


@app.get("/api/runs/{run_id}/graph")
def run_graph(run_id: str):
    """Return the persisted graph inputs for the Run analysis views.

    The action endpoint is intentionally a compact execution log.  The graph
    view needs the planner's attack chain and the Run's asset/evidence graph as
    well, so keep that contract separate instead of reconstructing it from
    request rows in the browser.
    """
    if coordinator_run(run_id):
        materialize_remote_run(run_id)
    root = directory(run_id)
    analysis_size(root)
    result = _read(_manifest_paths(root).get("result") or root / "result.json", {}) or {}
    knowledge_graph = result.get("knowledge_graph") if isinstance(result.get("knowledge_graph"), dict) else {}
    return {
        "knowledge_graph": {
            "nodes": knowledge_graph.get("nodes") if isinstance(knowledge_graph.get("nodes"), list) else [],
            "edges": knowledge_graph.get("edges") if isinstance(knowledge_graph.get("edges"), list) else [],
        },
        "attack_chain": result.get("attack_chain") if isinstance(result.get("attack_chain"), list) else [],
        "assets": result.get("assets") if isinstance(result.get("assets"), list) else [],
        "facts": result.get("facts") if isinstance(result.get("facts"), list) else [],
        "findings": result.get("findings") if isinstance(result.get("findings"), list) else [],
        "intents": result.get("intents") if isinstance(result.get("intents"), list) else [],
    }


@app.get("/api/runs/{run_id}/instructions")
def run_instructions(run_id: str):
    local = local_control(run_id)
    if not local:
        raise HTTPException(404, "이 Run에는 지시 기록이 없습니다")
    return {"run_id": run_id, "instructions": local.instructions(run_id)}


@app.post("/api/runs/{run_id}/approval")
def decide_run_approval(run_id: str, decision: ApprovalDecision):
    """A person approves or rejects the waiting action. The first decision wins, so AI and person cannot both decide it."""
    local = local_control(run_id)
    if not local:
        raise HTTPException(404, "real-time approval is not available for this Run")
    try:
        result = local.decide_approval(run_id, decision.step, decision.accept)
    except KeyError:
        raise HTTPException(404, "run not found") from None
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    store.add_audit("local-console", "approval." + ("approved" if decision.accept else "rejected"), "run", run_id,
                    detail={"step": decision.step})
    return result


@app.post("/api/runs/{run_id}/aitl")
def set_run_aitl(run_id: str, body: AitlSwitch):
    """The AITL button: hand waiting and future approvals to the AI judge, or take them back."""
    local = local_control(run_id)
    if not local:
        raise HTTPException(404, "AITL is not available for this Run")
    try:
        result = local.set_aitl(run_id, body.enabled)
    except KeyError:
        raise HTTPException(404, "run not found") from None
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    store.add_audit("local-console", "aitl." + ("on" if body.enabled else "off"), "run", run_id, detail={})
    return result


@app.get("/api/runs/{run_id}/overlay")
def run_overlay(run_id: str):
    return loader.load_capability_overlay(analysis_directory(run_id))


@app.get("/api/runs/{run_id}/usage")
def run_usage(run_id: str):
    root = analysis_directory(run_id)
    paths = _manifest_paths(root)
    config = _read(paths.get("config", root / "config.json"), {}) or {}
    result = _read(paths.get("result", root / "result.json"), {}) or {}
    usage = result.get("usage") or usage_for_run(root)
    calls = usage.get("calls") or []
    if not calls:
        calls = [event["usage"] for event in rows(agent_log(root))
                 if event.get("event") == "model_usage" and isinstance(event.get("usage"), dict)]
    fields = ("prompt_tokens", "completion_tokens", "total_tokens", "cache_read_tokens", "cache_creation_tokens")
    totals = {key: usage.get(key) for key in fields}
    for key in fields:
        if totals[key] is None and calls and all(isinstance(c.get(key), int) for c in calls):
            totals[key] = sum(c[key] for c in calls)
    # Aggregates the Agent measured itself (cost only when the operator gave rates), passed through as they are.
    measured = {key: usage[key] for key in ("cost_usd", "cost_complete", "cost_basis", "by_agent", "by_role", "calls_total",
                                            "failed_calls", "retries", "models", "scope", "completeness", "partial_reasons",
                                            "unmeasured_calls", "sessions", "cost_notes", "avoided_calls") if key in usage}
    measured.setdefault("calls_total", usage.get("calls") if isinstance(usage.get("calls"), int) else None)
    return {**totals, **measured, "budget": config.get("run_token_budget") or usage.get("budget"), "calls": [
        {"index": call.get("index", i), "prompt": call.get("prompt_tokens"), "completion": call.get("completion_tokens"),
         "cache_read": call.get("cache_read_tokens"), "cache_creation": call.get("cache_creation_tokens"),
         "latency_ms": call.get("latency_ms"), "model": call.get("model", config.get("model")),
         "requested_model": call.get("requested_model"),
         "provider": call.get("provider", config.get("provider")), "finish_reason": call.get("finish_reason")}
        for i, call in enumerate(calls, 1)]}


def _valid_cvss_vector(value) -> bool:
    try:
        return isinstance(value, str) and cvss.base_score(value) is not None
    except ValueError:
        return False


def _merge_observation(entry: dict, item: dict) -> None:
    """Fold one reported observation into the weakness it names. Several observations can name the same weakness: their evidence,
    components and recommendations are kept together, and the rating is the first well-formed CVSS vector with its rationale."""
    def listed(value) -> list:
        return [value] if isinstance(value, str) and value else [v for v in value or [] if isinstance(v, str) and v]

    entry["evidence_refs"] = list(dict.fromkeys([*entry["evidence_refs"], *(item.get("evidence_refs") or [])]))
    if isinstance(item.get("owasp_id"), str) and item["owasp_id"].strip() and not entry.get("owasp"):
        entry["owasp"] = {"id": item["owasp_id"].strip()}
    if not _valid_cvss_vector(entry.get("cvss")) and _valid_cvss_vector(item.get("cvss_vector")):
        entry["cvss"] = item["cvss_vector"]
        if item.get("cvss_rationale"):
            entry["cvss_rationale"] = item["cvss_rationale"]
    for field, source in (("affected_components", "affected_components"), ("mitigation", "recommendation")):
        merged = list(dict.fromkeys([*(entry.get(field) or []), *listed(item.get(source))]))
        if merged:
            entry[field] = merged


@app.get("/api/runs/{run_id}/weaknesses")
def run_weaknesses(run_id: str):
    root = analysis_directory(run_id)
    value = summary(root)
    paths = _manifest_paths(root)
    config = _read(paths.get("config", root / "config.json"), {}) or {}
    scenario_id = value.get("scenario") or ""
    catalog = scenario_catalog.get(scenario_id, {})
    known = {}
    live_findings = []
    databases = _agent_task_databases(root)
    for database in databases:
        try:
            with closing(sqlite3.connect(f"file:{database}?mode=ro", uri=True, timeout=0.2)) as db:
                if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='finding_records'").fetchone():
                    continue
                db.row_factory = sqlite3.Row
                # A database written before the agent recorded CVSS has no such columns: read them as empty, never lose the finding.
                columns = {row[1] for row in db.execute("PRAGMA table_info(finding_records)")}
                cvss_columns = ", ".join(f"fr.{name}" if name in columns else f"NULL AS {name}" for name in ("cvss_vector", "cvss_rationale"))
                for row in db.execute(
                    f"SELECT fr.cwe_id, fr.name, fr.severity, fr.status, fr.summary, {cvss_columns}, n.id AS node_id "
                    "FROM finding_records fr JOIN nodes n ON n.id=fr.node_id "
                    "WHERE fr.cwe_id IS NOT NULL ORDER BY fr.id"
                ):
                    cwe_id = valid_cwe(row["cwe_id"])
                    if not cwe_id:
                        continue
                    live_findings.append({
                        "id": cwe_id,
                        "name": row["name"],
                        "summary": row["summary"],
                        "severity": row["severity"],
                        "finding_status": row["status"],
                        "node_id": row["node_id"],
                        "cvss_vector": row["cvss_vector"],
                        "cvss_rationale": row["cvss_rationale"],
                    })
        except (OSError, sqlite3.Error):
            continue
    for item in (value.get("assessment") or {}).get("findings") or []:
        # An id the Console's CWE catalog does not know is not a weakness: it stays on the Run as an observation only.
        if isinstance(item, dict) and (key := valid_cwe(item.get("cwe_id"))):
            _merge_observation(known.setdefault(key, {"id": key, "name": item.get("title"), "evidence_refs": [],
                                                      "reported": True}), item)
    for item in live_findings:
        key = item["id"]
        entry = known.setdefault(key, {"id": key, "name": item["name"], "reported": True})
        # The rating of a finding the running agent recorded counts before the Run's assessment exists; the first well-formed one wins.
        if not _valid_cvss_vector(entry.get("cvss")) and _valid_cvss_vector(item.get("cvss_vector")):
            entry["cvss"] = item["cvss_vector"]
            if item.get("cvss_rationale"):
                entry["cvss_rationale"] = item["cvss_rationale"]
    if live_findings and not isinstance(value.get("assessment"), dict):
        # A structured finding recorded by the running agent is a candidate now;
        # it must not wait for finalization or be shown as a confirmed weakness.
        value = {**value, "assessment": {"conclusion": "finding_confirmed", "review_status": "pending"}}
    classification_text = json.dumps(
        {"goal": config.get("goal"), "adhoc": config.get("adhoc")},
        ensure_ascii=False,
    )
    explicit_cwes = {
        key
        for value_ in re.findall(r"\bCWE-[1-9][0-9]*\b", classification_text.upper())
        if (key := valid_cwe(value_))
    }
    catalog_cwes = scenario_taxonomy.resolve_cwe_ids(scenario_id, catalog.get("cwe_ids") or [])
    for item in scenario_taxonomy.for_cwes([*catalog_cwes, *explicit_cwes]):
        known.setdefault(item["id"], {**item, "reported": False})
    attacks = {
        item["id"]: item
        for item in scenario_taxonomy.for_scenario(scenario_id).get("attack", [])
    }
    if catalog.get("technique_id"):
        attacks.setdefault(catalog["technique_id"], {"id": catalog["technique_id"]})
    for technique_id in re.findall(r"\bT[0-9]{4}(?:\.[0-9]{3})?\b", classification_text.upper()):
        attacks.setdefault(technique_id, {"id": technique_id})
    observed = {}
    for action in loader.load_actions(root):
        if action.technique_id:
            observed.setdefault(action.technique_id, []).append(action.seq)
    result = findings.run_weaknesses(value, list(known.values()), list(attacks.values()), observed, value.get("goal_step"), store.weakness_reviews(run_id))
    if isinstance(value.get("verification_shadow"), dict):
        result["verification_shadow"] = value["verification_shadow"]
    live_by_cwe = {item["id"]: item for item in live_findings}
    for weakness in result["weaknesses"]:
        live = live_by_cwe.get(weakness["id"])
        if live:
            weakness.update(summary=live["summary"], severity=live["severity"], finding_status=live["finding_status"], node_id=live["node_id"])
    return result


@app.post("/api/runs/{run_id}/weaknesses/{cwe_id}/review")
def review_weakness(run_id: str, cwe_id: str, body: WeaknessReviewDecision):
    current = run_weaknesses(run_id)
    item = next((w for w in current["weaknesses"] if w["id"] == cwe_id), None)
    if not item or item["state"] not in {"candidate", "confirmed", "rejected"}:
        raise HTTPException(404, "검토할 취약점이 없습니다.")
    store.set_weakness_review(run_id, cwe_id, body.status, body.note, "local-console")
    store.add_audit("local-console", "weakness." + body.status, "run", run_id, detail={"cwe_id": cwe_id})
    return run_weaknesses(run_id)


@app.get("/api/runs/{run_id}/artifacts")
def artifacts(run_id: str):
    if coordinator_run(run_id):
        materialize_remote_run(run_id)
    root = directory(run_id)
    catalog = inventory(root)
    result = []
    remaining = 256 * 1024
    for source, entries in catalog.items():
        for name, entry in entries.items():
            label = f"{source}/{name}"
            row = {"name": label, "path": label, "source": source, "size": entry["bytes"],
                   "type": "file", "media_type": "application/octet-stream", "viewable": False,
                   "downloadable": True, **entry}
            if (source == "agent" and name in {"events.jsonl", "agent/events.jsonl", "source.json", "result.json", "web-review.json", "verification-shadow.json"}
                    and entry["bytes"] <= min(remaining, 64 * 1024)):
                path = file_path(root, name)
                if path.is_file() and path.stat().st_size == entry["bytes"] and sha(path) == entry["sha256"]:
                    try:
                        row.update(content=path.read_text(encoding="utf-8"), viewable=True,
                                   type=path.suffix[1:], media_type="application/json" if name.endswith(".json") else "application/x-ndjson")
                        remaining -= entry["bytes"]
                    except UnicodeError:
                        pass
            result.append(row)
    return result


@app.get("/api/runs/{run_id}/artifacts/{source}/{name:path}/download")
def download(run_id: str, source: str, name: str):
    if coordinator_client and not (RUNS / run_id / ".inventory.json").is_file():
        materialize_remote_run(run_id)
    root = directory(run_id)
    # The published web Console historically requested local runner files
    # under ``agent/``.  The current local orchestrator stores its canonical
    # snapshots at the Run root, where loaders and reports consume them. Keep
    # this narrow read-only alias so a mobile Run can use the same detail page
    # without duplicating or moving the signed result after completion.
    local_aliases = {
        "agent/result.json": "result.json",
        "agent/agent-config.json": "agent-config.json",
    }
    resolved_name = local_aliases.get(name, name) if source == "agent" and not coordinator_run(run_id) else name
    if resolved_name not in inventory(root).get(source, {}):
        raise HTTPException(404, "파일 없음")
    path = file_path(root / "gateway-export" if source == "gateway" else root, resolved_name)
    if source == "gateway" and verified_gateway(root, inventory(root)["gateway"]) != "verified":
        raise HTTPException(409, "Gateway export integrity could not be verified")
    return FileResponse(path, filename=path.name, media_type="application/octet-stream")


def rows(path):
    if not path.is_file():
        return []
    if path.stat().st_size > 32 * 1024 * 1024:
        raise HTTPException(413, "이 이벤트 파일은 대화형 판정 크기를 초과합니다. 원본은 다운로드할 수 있습니다.")
    with path.open(encoding="utf-8") as stream:
        lines = stream.readlines()
    result = []
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
            if not isinstance(value, dict):
                raise ValueError("expected an event object")
        except (ValueError, UnicodeError):
            # A live Run keeps appending to this file without atomic line writes, so a
            # concurrent reader can observe a torn/partial line anywhere, not only at the
            # end. Skip it rather than failing the whole read; it is retried on the next poll.
            continue
        result.append(value)
    return result


def agent_log(root):
    native = root / "agent/events.jsonl"
    return native if native.is_file() else root / "agent_events.jsonl"


def archived_events(events, offset, limit):
    fields = {"event","kind","timestamp","action_id","event_id","phase","status","type",
              "role","worker_id","worker_role","session_id","intent_id","parent_session_id",
              "agent_group","intent","action","finding","content"}
    return {"total":len(events),"next_offset":offset+limit if offset+limit<len(events) else None,
            "events":[{**{k:v for k,v in row.items() if k in fields},"seq":i}
                      for i,row in enumerate(events[offset:offset+limit],offset+1)]}


@app.get("/api/runs/{run_id}/evidence")
def sealed(run_id: str):
    if coordinator_run(run_id):
        return orchestrator.evidence(run_id)
    root = directory(run_id)
    analysis_size(root)
    result = _read(_manifest_paths(root).get("result",root/"result.json"),{}) or {}
    if not result.get("evidence_bundle"):
        raise HTTPException(404,"봉인된 evidence_bundle이 없습니다.")
    return result["evidence_bundle"]


def _run_result(run_id: str) -> dict:
    if coordinator_run(run_id):
        detail = orchestrator.run_detail(run_id)
        remote_run = detail.get("run") if isinstance(detail, dict) else None
        if not isinstance(remote_run, dict):
            raise HTTPException(404, "run not found")
        return remote_run.get("result") or {}
    root = directory(run_id)
    analysis_size(root)
    return _read(_manifest_paths(root).get("result", root / "result.json"), {}) or {}


@app.get("/api/runs/{run_id}/proof-bundle")
def proof_bundle_status(run_id: str):
    result = _run_result(run_id)
    assessment = result.get("assessment") if isinstance(result.get("assessment"), dict) else {}
    proof = assessment.get("proof_bundle")
    if proof is None:
        return {"available": False, "valid": False, "sha256": None}
    return {"available": True, "valid": verify_proof_bundle(proof, result),
            "sha256": proof.get("sha256") if isinstance(proof, dict) else None}


@app.get("/api/runs/{run_id}/assessment-review")
def assessment_review(run_id: str):
    result = _run_result(run_id)
    saved = stored_review(run_id)
    if saved:
        return saved
    assessment = result.get("assessment") if isinstance(result.get("assessment"), dict) else {}
    return {
        "run_id": run_id,
        "status": assessment.get("review_status") or "pending",
        "note": assessment.get("review_note"),
        "reviewed_at": assessment.get("reviewed_at"),
        "reviewed_by": assessment.get("reviewed_by"),
    }


class AssessmentDecision(BaseModel):
    status: Literal["accepted", "rejected"]
    note: str | None = Field(default=None, max_length=4000)


@app.post("/api/runs/{run_id}/assessment-review")
def record_assessment_review(run_id: str, decision: AssessmentDecision):
    result = _run_result(run_id)
    assessment = result.get("assessment")
    if not isinstance(assessment, dict) or not assessment:
        raise HTTPException(404, "assessment not found")
    if assessment.get("review_status") in {"accepted", "rejected"}:
        raise HTTPException(409, "assessment already reviewed")
    if decision.status == "accepted" and assessment.get("conclusion") == "finding_confirmed":
        if not verify_proof_bundle(assessment.get("proof_bundle"), result):
            raise HTTPException(409, "confirmed finding requires intact proof")
    reviewed_at = store._now()
    actor = "local-console"
    with store._connect() as db:
        written = db.execute(
            "INSERT INTO assessment_reviews(run_id,status,note,reviewed_at,reviewed_by) "
            "VALUES (?,?,?,?,?) ON CONFLICT(run_id) DO NOTHING",
            (run_id, decision.status, decision.note, reviewed_at, actor),
        ).rowcount
    if not written:
        raise HTTPException(409, "assessment already reviewed")
    return {"assessment": {**assessment, "review_status": decision.status, "review_note": decision.note,
                           "reviewed_at": reviewed_at, "reviewed_by": actor}}


@app.get("/api/runs/{run_id}/roe-compliance")
def compliance(run_id: str):
    return _ttl_cached("compliance", run_id, lambda: _compliance_build(run_id))


def _compliance_build(run_id: str):
    if coordinator_run(run_id):
        detail = orchestrator.run_detail(run_id)
        remote_run = detail.get("run") if isinstance(detail, dict) else None
        if remote_run:
            result = remote_run.get("result") or {}
            assessment = result.get("assessment") or {}
            status = result.get("status") or (detail.get("summary") or {}).get("status")
            roe = result.get("roe_compliance") or {}
            overall = roe.get("overall_assessment") or ("INCONCLUSIVE" if status in {"running", "queued"} else "NOT_EVALUATED")
            root = materialize_remote_run(run_id, detail)
            gateway = verified_gateway(root, inventory(root)["gateway"])
            return {"run_id": run_id, "overall_assessment": overall if gateway == "verified" else "INCONCLUSIVE",
                    "source": "coordinator", "gateway_manifest": gateway,
                    "evidence_status": assessment.get("evidence_status"), "assessment": assessment}
    root = directory(run_id)
    analysis_size(root)
    paths = _manifest_paths(root)
    def material(k, name):
        return _read(paths.get(k, root / name), {}) or {}
    config = material("config", "config.json")
    result = material("result", "result.json")
    snapshot = config.get("roe_policy_snapshot") or result.get("roe_policy_snapshot")
    # Local release Runs may use the AI approval gate without a structured
    # coordinator policy snapshot. In that mode the durable local judgement is
    # still the source of truth; do not turn the ROE page into a 500 response.
    if not snapshot and isinstance(result.get("roe"), dict):
        stored = result["roe"]
        return {
            "run_id": run_id,
            "overall_assessment": stored.get("overall_assessment") or (
                "COMPLIANT" if stored.get("compliant") is True else
                "VIOLATED" if stored.get("compliant") is False else "NOT_EVALUATED"
            ),
            "source": "local-ai-gate",
            "evidence_status": "partial" if stored.get("summary", {}).get("evaluated_actions") else (
                "evaluated" if (stored.get("enforcement", {}).get("ai_judged", 0) or
                                 stored.get("enforcement", {}).get("human_decided", 0)) else "not_evaluated"
            ),
            "roe": stored,
        }
    entries = inventory(root)
    gateway = root / "gateway-export"
    gw = gateway_status(gateway, entries["gateway"])
    native = check_native(root, material("manifest", "evidence_manifest.json"), snapshot, paths)
    try:
        agent_events = rows(agent_log(root))
        recorded = _read(gateway / "manifest.json", {}) if gw == "verified" else {}
        linked = {x["path"] for x in recorded.get("files", [])}
        gw_events = rows(gateway / "events.jsonl") if "events.jsonl" in linked else []
    except (ValueError, UnicodeError) as exc:
        raise HTTPException(422, "이벤트 원본의 JSON 형식을 확인하세요.") from exc
    existing_assembly = result.get("evidence_assembly") or {}
    assembly = build_run_evidence_assembly(run_id=run_id, request={}, final_status=result.get("status", "unknown"),
        primary_error=None, cleanup_errors=[], archive_errors=[], evidence_bundle=None, gateway_evidence={},
        target_evidence={}, attacker_result={}, agent_events=agent_events)
    # A byte-for-byte copy does not prove that a producer captured every event.
    if native["integrity_status"] == "verified" and existing_assembly.get("run_id") == run_id and isinstance(existing_assembly.get("source_capture_status"), dict):
        assembly = dict(existing_assembly, source_capture_status=dict(existing_assembly["source_capture_status"]))
    declared = existing_assembly.get("source_capture_status") or {}
    assembly["source_capture_status"]["attacker"] = declared.get("attacker", "unknown")
    assembly["source_capture_status"]["gateway"] = "failed" if gw == "failed" else "unknown"
    if gw == "verified" and "events.jsonl" in linked:
        assembly["source_capture_status"]["gateway"] = declared.get("gateway", "unknown")
    agent_actions = [{**a, "linked_requests":[]} for a in actions(run_id)]
    return evaluate_run(run_id=run_id, policy_snapshot=snapshot, actions=agent_actions,
                        gateway_events=gw_events, agent_events=agent_events, evidence_assembly=assembly, manifest=native)


def verified_gateway(root, catalog):
    if (_read(root / ".gateway-check.json", {}) or {}).get("status") == "failed":
        return "failed"
    if "manifest.json" in catalog:
        path = root / "gateway-export/manifest.json"
        if not path.is_file() or sha(path) != catalog["manifest.json"]["sha256"]:
            return "failed"
    return gateway_status(root / "gateway-export", catalog)


@app.get("/api/runs/{run_id}/gateway-evidence")
def gateway_evidence(run_id: str):
    root = materialize_remote_run(run_id) if coordinator_run(run_id) else directory(run_id)
    catalog = inventory(root)["gateway"]
    status = verified_gateway(root, catalog)
    result = _read(root / "result.json", {}) or {}
    evidence = result.get("evidence") or {}
    declared = evidence.get("manifest") if isinstance(evidence, dict) and evidence.get("run_id") == run_id else None
    manifest = _read(root / "gateway-export/manifest.json", {}) or declared or {}
    return {"run_id": run_id, "integrity": status, "manifest": manifest,
            "available_files": sorted(catalog) if status == "verified" else []}


@app.get("/api/runs/{run_id}/gateway-events")
def gateway_events(run_id: str):
    evidence = gateway_evidence(run_id)
    if evidence["integrity"] != "verified":
        raise HTTPException(409, "Gateway export has not been verified")
    if "events.jsonl" not in evidence["available_files"]:
        raise HTTPException(404, "no archived Gateway events")
    try:
        return rows(directory(run_id) / "gateway-export/events.jsonl")
    except (UnicodeError, ValueError) as exc:
        raise HTTPException(422, "invalid Gateway events") from exc


@app.get("/api/product/integrity/{run_id}")
def integrity(run_id: str):
    if coordinator_run(run_id):
        materialize_remote_run(run_id)
    root = directory(run_id)
    catalog = inventory(root)
    mismatches = []
    for source, entries in catalog.items():
        if not isinstance(entries, dict):
            continue
        base = root if source == "agent" else root / "gateway-export"
        for name, claim in entries.items():
            if not isinstance(claim, dict) or not isinstance(claim.get("sha256"), str):
                continue
            path = file_path(base, name)
            if not path.is_file() or sha(path) != claim["sha256"]:
                mismatches.append(source + "/" + name)
    return {"run_id":run_id, "archive_mismatches":mismatches, "gateway_manifest":verified_gateway(root, catalog.get("gateway", {}))}


@app.get("/api/runs/{run_id}/finding-verification")
def run_finding_verification(run_id: str):
    """The Agent verifier's verdict per finding next to the Run's real Gateway manifest status. Shadow verdicts are advisory."""
    root = directory(run_id)
    return {"run_id": run_id, **finding_verification.read(root),
            "gateway_manifest": integrity(run_id)["gateway_manifest"]}


@app.get("/api/runs/{run_id}/findings")
def run_findings(run_id: str):
    """Normalized Findings contract for the Findings page; all sources stay labelled."""
    return _ttl_cached("run_findings", run_id, lambda: _run_findings_build(run_id))


def _run_findings_build(run_id: str):
    root = directory(run_id)
    audit = integrity(run_id)
    verification = finding_verification.read(root)
    gateway = gateway_evidence(run_id)
    result = _run_result(run_id)
    assessment = result.get("assessment") if isinstance(result.get("assessment"), dict) else {}
    evidence = result.get("evidence_bundle") or {}
    return finding_view.build(run_id=run_id, weaknesses=run_weaknesses(run_id).get("weaknesses", []),
                              verification=verification, policy_trace=run_policy_trace(run_id),
                              evidence=evidence, gateway=gateway, integrity=audit,
                              assessment_findings=assessment.get("findings") if isinstance(assessment.get("findings"), list) else [])


@app.get("/api/runs/{run_id}/evidence/links")
def run_evidence_links(run_id: str):
    """Evidence lineage without exposing filtered request or response bodies."""
    return _ttl_cached("run_evidence_links", run_id, lambda: _run_evidence_links_build(run_id))


def _run_evidence_links_build(run_id: str):
    root = directory(run_id)
    audit = integrity(run_id)
    gateway = gateway_evidence(run_id)
    evidence = _run_result(run_id).get("evidence_bundle") or {}
    findings = run_findings(run_id)["items"]
    return finding_view.evidence_links(run_id=run_id, evidence=evidence, actions=actions(run_id), findings=findings,
                                      gateway=gateway, integrity=audit)


def _build_run_report(run_id: str):
    item = run(run_id)
    path = directory(run_id)
    paths = _manifest_paths(path)
    config = _read(paths.get("config", path / "config.json"), {}) or {}
    result = _read(paths.get("result", path / "result.json"), {}) or {}
    activity = actions(run_id)
    weaknesses = run_weaknesses(run_id)
    doc = report.seed(item, config, result, weaknesses, activity)
    doc.customer = item.get("environment") or ""
    doc.scope.targets = [config["target_url"]] if isinstance(config.get("target_url"), str) else doc.scope.targets
    if config.get("execution_mode") == "web_review":
        web_review_run.fill_report(doc, json.loads((path / "web-review.json").read_bytes()))
    else:
        audit = integrity(run_id)
        integrity_summary = (f"실행 ID · {run_id}\nGateway manifest · {audit['gateway_manifest']}\n"
                             f"보관본 해시 불일치 · {len(audit['archive_mismatches'])}\nRoE · {compliance(run_id)['overall_assessment']}")
        doc.executive_summary = "\n\n".join(filter(None, (doc.executive_summary, integrity_summary)))
        if notice := customer_report.simulation_notice(item):
            doc.executive_summary = f"{notice}\n{doc.executive_summary}"
    derived = {**report.derive(item, result, weaknesses, activity, doc), "finding_verification": finding_verification.read(path), "coverage": native_coverage.read(path)}
    normalized = run_findings(run_id)
    evidence_links = run_evidence_links(run_id)
    usage = run_usage(run_id)
    roe = compliance(run_id)
    shown = lambda value: "Not measured" if value is None or value == "" or value == {} or value == [] else (json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value))
    states = normalized.get("counts", {})
    postrun = normalized.get("postrun_observation_counts", {})
    independent = sum(1 for row in normalized.get("items", []) if row.get("independent_verification"))
    safe_proof = sum(len(row.get("safe_proof") or []) for row in normalized.get("items", []))
    integration = (
        ("Assessment Objective", shown(doc.scope.objective)),
        ("Applied Run Contract", shown({key: config.get(key) for key in ("environment", "model", "run_token_budget", "max_steps", "timeout_sec", "execution_mode") if config.get(key) is not None})),
        ("Objective Coverage", shown(derived.get("coverage"))),
        ("Run-time Verification: Verified / Inconclusive / Refuted / Not Verified", f"{states.get('verified', 0)} / {states.get('inconclusive', 0)} / {states.get('refuted', 0)} / {states.get('not_verified', 0)}"),
        ("Post-run Gateway Observation Check: Verified / Inconclusive / Refuted / Not Verified (cited observation only; vulnerability and CWE not established)",
         shown(" / ".join(str(postrun.get(key, 0)) for key in ("verified", "inconclusive", "refuted", "not_verified")) if normalized.get("independent", {}).get("available") else None)),
        ("Reachability", shown([row.get("reachability") for row in normalized.get("items", []) if row.get("reachability") is not None] or None)),
        ("Evidence References", shown(len(evidence_links.get("references", [])) if evidence_links.get("references") is not None else None)),
        ("Independent Verification (vulnerability level)", shown(independent if normalized.get("independent", {}).get("available") else None)),
        ("Safe Proof", shown(safe_proof if normalized.get("items") else None)),
        ("RoE Compliance", shown(roe.get("overall_assessment"))),
        ("Token Usage", shown(usage.get("total_tokens"))),
        ("Actual API Cost", shown(usage.get("cost_usd"))),
        ("Model Calls", shown(usage.get("calls_total"))),
        ("Termination Reason", shown(item.get("termination_reason"))),
        ("Limitations", shown((item.get("assessment") or {}).get("limitations"))),
        ("Remediation / Retest", "Recorded in finding sections" if doc.findings else "Not measured"),
    )
    return {"run_id":run_id, "language": config.get("language") or "en", "doc":doc.model_dump(), "versions":[], "findings":report.scored(doc),
            "derived":{**derived, "evidence_links": evidence_links, "usage": usage, "roe_compliance": roe}, "persisted":False, "read_only":True,
            "customer_sources":{"run":item, "weaknesses":weaknesses.get("weaknesses", []), "targets":doc.scope.targets, "integration": integration}}


def _persist_finished_run_report(run_id: str) -> None:
    """Materialize the exact payload the UI and exports consume after a terminal Run."""
    payload = _build_run_report(run_id)
    store.save_run_report(run_id, payload, updated_by="agent")


@app.get("/api/runs/{run_id}/report")
def report_view(run_id: str):
    stored = store.run_report(run_id)
    if stored is not None:
        payload = dict(stored["payload"])
        payload["persisted"] = True
        payload["revision"] = stored["revision"]
        payload["updated_at"] = stored["updated_at"]
        payload["updated_by"] = stored["updated_by"]
        return payload
    payload = _build_run_report(run_id)
    status = ((payload.get("customer_sources") or {}).get("run") or {}).get("status")
    if status not in {"queued", "starting", "running", "stopping", "paused", "waiting"}:
        try:
            stored = store.save_run_report(run_id, payload, updated_by="console-lazy")
        except Exception:  # noqa: BLE001 - a report read must remain available if persistence is temporarily locked
            return payload
        payload = dict(stored["payload"])
        payload["persisted"] = True
        payload["revision"] = stored["revision"]
        payload["updated_at"] = stored["updated_at"]
        payload["updated_by"] = stored["updated_by"]
    return payload


def environment_snapshot(name, selection):
    payloads = []
    limited = []
    start, end = selection.start_date.isoformat(), selection.end_date.isoformat()
    for root in loader.dirs():
        row = summary(root)
        if row.get("analysis_limited"):
            limited.append("크기 제한으로 일부 보관 기록을 대조하지 못했습니다.")
            continue
        if row.get("environment") != name or not environment_report.in_period(row, start, end):
            continue
        paths = _manifest_paths(root)
        config = _read(paths.get("config", root / "config.json"), {}) or {}
        result = _read(paths.get("result", root / "result.json"), {}) or {}
        payload = report_view(root.name)
        payload["persisted"] = False  # A generated Run report is not a signed legacy scope.
        payload["customer_sources"]["finished_at"] = result.get("finished_at") or (result.get("timing") or {}).get("ended_at")
        payload["environment_sources"] = {"policy": config.get("roe_policy_snapshot"), "result": result}
        payloads.append(payload)
    return environment_report.freeze(name, selection, payloads, limits=limited)


@app.post("/api/environments/{name}/report/export.docx")
async def environment_word(name: str, body: environment_report.Selection):
    try:
        snapshot = await run_in_threadpool(environment_snapshot, name, body)
    except environment_report.ScopeError as exc:
        raise HTTPException(409, str(exc)) from exc
    combined = environment_report.aggregate(snapshot)
    reviewed = await environment_review.review(combined)
    data = await run_in_threadpool(customer_docx.render_environment, combined, reviewed)
    return Response(data, media_type=customer_docx.CONTENT_TYPE, headers={
        "Content-Disposition": 'attachment; filename="Tempera-environment-report.docx"',
        "X-Report-Snapshot": snapshot.id, "Cache-Control": "private, no-store"})


@app.get("/api/runs/{run_id}/report/export.docx")
def word(run_id: str):
    # customer_report.build() only ever marks a finding CONFIRMED when it can check the proof bundle against the
    # Run's own sealed evidence (agent_events/browser_events/evidence) in result.json; without `sealed` every
    # finding falls back to "증빙 미확인" even when the Gateway independently captured the proof.
    root = materialize_remote_run(run_id) if coordinator_run(run_id) else directory(run_id)
    sealed = _read(_manifest_paths(root).get("result", root / "result.json"), {}) or {}
    data = customer_docx.render(customer_report.build(report_view(run_id), sealed=sealed))
    return Response(data, media_type=customer_docx.CONTENT_TYPE,
                    headers={"Content-Disposition":f'attachment; filename="Tempera-{run_id}.docx"'})


class Draft(BaseModel):
    field: str


@app.post("/api/runs/{run_id}/report/draft")
async def draft(run_id: str, body: Draft):
    if body.field != "executive_summary":
        raise HTTPException(422, "실행 요약 필드를 선택하세요.")
    row, api_key = provider_credentials()
    if row is None and not api_key:
        raise HTTPException(409, "배포 설정에서 AI 연결을 먼저 설정하세요.")
    settings = row if row is not None else DEFAULT_DEEPSEEK_PROFILE
    audit = integrity(run_id)
    facts = {"gateway_manifest": audit["gateway_manifest"], "hash_mismatches": len(audit["archive_mismatches"]),
             "roe_assessment": compliance(run_id)["overall_assessment"]}
    headers = {"Authorization": "Bearer " + api_key} if api_key else {}
    async with httpx.AsyncClient(timeout=60, follow_redirects=False, trust_env=False) as client:
        try:
            reply = await client.post(settings["endpoint"] + "/chat/completions", headers=headers, json={
                "model":settings["model"], "messages":report_ai.messages_for("executive_summary", facts)})
            reply.raise_for_status()
            text = reply.json()["choices"][0]["message"]["content"]
            if not isinstance(text, str) or not text.strip():
                raise ValueError()
        except httpx.TimeoutException:
            raise HTTPException(504, "모델 서버 응답 시간이 초과되었습니다.") from None
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status in (401, 403):
                raise HTTPException(502, f"모델 서버가 인증을 거부했습니다(HTTP {status}). API 키와 권한을 확인하세요.") from None
            if status == 429:
                raise HTTPException(503, "모델 서버의 요청 한도에 도달했습니다(HTTP 429). 잠시 후 다시 시도하세요.") from None
            raise HTTPException(502, f"모델 서버가 HTTP {status} 응답을 반환했습니다.") from None
        except httpx.RequestError:
            raise HTTPException(502, "모델 서버와 통신할 수 없습니다. Endpoint 주소와 네트워크 연결을 확인하세요.") from None
        except (KeyError, ValueError, IndexError, TypeError):
            raise HTTPException(502, "모델 서버 응답에서 보고서 초안 텍스트를 읽을 수 없습니다.") from None
    return {"field":body.field, "finding_id":None, "model":settings["model"], "draft":text[:report_ai.DRAFT_LIMIT],
            "warnings":report_ai.check(text, facts)}


def event_rows(history):
    result = []
    for run in history:
        if run.get("analysis_limited"):
            continue
        run_id = run["run_id"]
        root = directory(run_id)
        native = agent_log(root)
        source = rows(native) if native.is_file() else actions(run_id)
        for seq, row in enumerate(source, 1):
            item = {**row, "run_id": run_id, "seq": row.get("seq") or seq,
                    "model": row.get("model") or run.get("model"),
                    "scenario": row.get("scenario") or run.get("scenario"),
                    "environment": row.get("environment") or run.get("environment")}
            action = item.get("action") if isinstance(item.get("action"), dict) else {}
            if action:
                item.setdefault("method", action.get("method"))
                item.setdefault("path", action.get("url") or action.get("path") or action.get("target"))
                item.setdefault("status_code", action.get("status_code"))
                item.setdefault("decision", action.get("decision") or action.get("status"))
                item.setdefault("roe_status", action.get("roe_status"))
                item.setdefault("declaration_mismatch", action.get("declaration_mismatch"))
            finding = item.get("finding") if isinstance(item.get("finding"), dict) else {}
            if finding:
                item.setdefault("cvss_score", finding.get("cvss_score") or finding.get("score"))
                item.setdefault("severity", finding.get("severity"))
            result.append(item)
    return result


def in_period(timestamp, since, until):
    if not since and not until:
        return True
    when = stats._parse(timestamp)
    floor = since.replace(tzinfo=timezone.utc) if since and since.tzinfo is None else since
    ceiling = until.replace(tzinfo=timezone.utc) if until and until.tzinfo is None else until
    return bool(when and (not floor or when >= floor) and (not ceiling or when <= ceiling))


def _with_review_state(found: list[dict]) -> list[dict]:
    """Attach each alert's stored review state and the Case it was escalated into, if any."""
    ids = [item["alert_id"] for item in found]
    states, cases = store.alert_statuses(ids), store.case_of_alerts(ids)
    for item in found:
        state = states.get(item["alert_id"])
        item["status"] = state["status"] if state else "new"
        item["status_updated_at"] = state["updated_at"] if state else None
        item["status_updated_by"] = state["updated_by"] if state else None
        item["verdict"] = state["verdict"] if state else None
        item["assignee"] = state.get("assignee") if state else None
        item["case_id"] = cases.get(item["alert_id"])
    return found


def local_alert_rows(paths):
    rows = []
    for path in paths:
        if summary(path).get("analysis_limited"):
            continue
        for seq, action in enumerate(loader.load_actions(path), 1):
            row = action.model_dump()
            rows.append({**row, "run_id": path.name, "seq": row.get("seq", seq)})
    return _with_review_state(alerts_from_events(rows))


def recent_local_alerts():
    return local_alert_rows(loader.dirs()[:50])


def alerts_by_ids(ids):
    wanted = set(ids)
    run_ids = {key.rsplit("#", 1)[0] for key in wanted}
    paths = [path for path in loader.dirs() if path.name in run_ids]
    return [row for row in local_alert_rows(paths) if row["alert_id"] in wanted]


def run_bundle(run_id):
    path = directory(run_id)
    analysis_size(path)
    config_path = _manifest_paths(path).get("config", path / "config.json")
    return RunSummary.model_validate(summary(path)), _read(config_path, {}), loader.load_actions(path)


@app.get("/api/alerts")
def alerts(runs: int = Query(200, ge=1, le=200), limit: int = Query(2000, ge=1, le=5000),
           status: str | None = None, scenario: str | None = None, model: str | None = None,
           run_id: str | None = None, since: datetime | None = None, until: datetime | None = None,
           severity: str | None = None, rule_id: str | None = None):
    history = [r for p in loader.dirs() if (r := summary(p)) and (not scenario or scenario == r["scenario"])
               and (not model or model == r.get("model")) and (not run_id or run_id == r["run_id"])][:runs]
    found = [a for a in _with_review_state(alerts_from_events(event_rows(history)))
             if in_period(a.get("timestamp"), since, until) and (not severity or severity == a["severity"])
             and (not rule_id or rule_id == a["rule_id"]) and (not status or a["status"] == status)]
    return {"runs":len(history),"total":len(found),"truncated":len(found)>limit,"alerts":found[:limit]}


@app.get("/api/overview")
def overview(since: datetime | None = None, until: datetime | None = None, days: int = Query(14, ge=1, le=60)):
    deleted_ids = set()
    try:
        with store._connect() as db:
            deleted_ids = {row[0] for row in db.execute("SELECT run_id FROM deleted_runs").fetchall()}
    except Exception:
        pass
    history = [r for p in loader.dirs() if p.name not in deleted_ids and (r := summary(p)) and r.get("status") != "draft" and in_period(r.get("started_at"), since, until) and r.get("run_id") not in deleted_ids]
    events = [r for r in event_rows(history) if in_period(r.get("timestamp"), since, until)]
    # Only Runs that reported tokens count; with none reported the total is unknown (None), not 0.
    measured_tokens = [r["tokens_total"] for r in history if type(r.get("tokens_total")) is int]
    token_total = sum(measured_tokens) if measured_tokens else None
    found = _with_review_state(alerts_from_events(events))
    alert = stats.alert_summary(found)
    cases = stats.case_summary(store.list_cases(), datetime.now(timezone.utc))
    attack = stats.attack_summary(events)
    return {"generated_at":store._now(),"runs":len(history),"token_usage":{"total_tokens":token_total,"measured_runs":len(measured_tokens)},"freshness":stats.freshness(history),"alerts":alert,
            "cases":cases,"attack":attack,"prevention":stats.prevention(events),"detection":stats.detection(),
            "assessment":assessment_summary(events,found),"validation":stats.validation(events),
            "daily_alerts":stats.daily_alerts(found,days),"top_rules":stats.top_rules(found),"top_techniques":stats.top_techniques(events),
            "risk_heatmap":stats.risk_heatmap(history),"queue":stats.action_queue(alert,cases,history,attack),
            "recent_alerts":found[:8],"recent_runs":history[:8],"running_runs":[]}


app.include_router(cases.create_router(store, alerts_by_ids))
app.include_router(notifications.create_router(store))
app.include_router(remediations.create_router(store, directory, run_bundle, lambda run_id: {
    item.get("id") for item in run_findings(run_id).get("items", []) if item.get("id")
}))
def roe_llm_complete(system: str, user: str) -> str | None:
    """One answer from the registered LLM (the active profile of the LLM page), or None when none is usable. Used to read RoE documents."""
    row, key = provider_credentials()
    if row:
        provider, model, endpoint = (row["provider"] or "").strip().lower(), (row["model"] or "").strip(), (row["endpoint"] or "").strip().rstrip("/")
    else:
        key = local_deepseek_key(None)
        provider, model, endpoint = DEFAULT_DEEPSEEK_PROFILE["provider"], DEFAULT_DEEPSEEK_PROFILE["model"], DEFAULT_DEEPSEEK_PROFILE["endpoint"]
    endpoint = endpoint or {"openai": "https://api.openai.com/v1", "anthropic": "https://api.anthropic.com", "deepseek": "https://api.deepseek.com"}.get(provider, "")
    if not (model and endpoint) or (not key and provider in ("openai", "anthropic", "deepseek")):
        return None
    try:
        with httpx.Client(timeout=120, follow_redirects=False, trust_env=False) as client:
            if provider == "anthropic":
                url = endpoint + ("/messages" if endpoint.endswith("/v1") else "/v1/messages")
                response = client.post(url, headers={"x-api-key": key or "", "anthropic-version": "2023-06-01"},
                                       json={"model": model, "max_tokens": 4096, "temperature": 0, "system": system,
                                             "messages": [{"role": "user", "content": user}]})
                response.raise_for_status()
                return "".join(part.get("text", "") for part in response.json().get("content", []) if isinstance(part, dict))
            url = endpoint + "/chat/completions" if (urlsplit(endpoint).path.strip("/") or provider == "deepseek") else endpoint + "/v1/chat/completions"
            headers = {"Authorization": f"Bearer {key}"} if key else {}
            # DeepSeek reasons for tens of seconds before answering unless told not to; reading a document does not need it.
            extra = {"thinking": {"type": "disabled"}, "response_format": {"type": "json_object"}} if provider == "deepseek" else {}
            response = client.post(url, headers=headers, json={"model": model, "temperature": 0, "messages": [
                {"role": "system", "content": system}, {"role": "user", "content": user}], **extra})
            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"] or ""
    except httpx.HTTPStatusError as exc:
        raise RuntimeError(f"LLM 호출 실패: HTTP {exc.response.status_code}") from None
    except (httpx.RequestError, KeyError, IndexError, ValueError) as exc:
        raise RuntimeError(f"LLM 호출 실패: {type(exc).__name__}") from None


app.include_router(roe.create_router(store, roe_llm_complete))
app.include_router(defense_replays.router)

app.state.operator_check = _has_control
from console.backend.page_reads import register_page_reads
register_page_reads(app, store, STATE, loader, summary, analysis_directory, actions, rows, agent_log, in_period, scenario_catalog)
if hasattr(orchestrator, "prior_knowledge"):
    orchestrator.prior_knowledge = app.state.prior_knowledge


@app.get("/", include_in_schema=False)
@app.get("/start", include_in_schema=False)
@app.get("/start/", include_in_schema=False)
def homepage():
    index = (BASE / "frontend/index.html").read_text(encoding="utf-8")
    return HTMLResponse(index, headers={"Cache-Control":"no-cache"})


mount_frontend(app, BASE / "frontend", homepage)
