"""Presentation and input validation for registered web environments."""
import hashlib
import ipaddress
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx

from fastapi import HTTPException
from console.contracts.models import EnvironmentApproval
from console.backend.runs import readiness as readiness_logic
from console.backend.scenario_domain import scope_rules


def validate_scope(values):
    scope = values.get("scope") or {}
    invalid = scope_rules.invalid_entries((values.get("excluded_hosts") or []) + scope.get("allowed", []))
    if invalid:
        raise HTTPException(422, {"error": "invalid_scope_entries", "entries": invalid})
    try:
        scope_rules.parse_ports(scope.get("ports", ""))
    except ValueError as exc:
        raise HTTPException(422, {"error": "invalid_ports", "reason": str(exc)}) from exc
    window = scope.get("window")
    if window and (any(day not in range(7) for day in window["days"])
                   or scope_rules.window_state(datetime.now(timezone.utc), window)["state"] == "invalid"):
        raise HTTPException(422, {"error": "invalid_window"})


def web_candidate(row, token, observation=None):
    target = urlsplit(row["base_url"])
    if token and (target.scheme != "https" or not re.fullmatch(r"[A-Za-z0-9._~+/=-]+", token)):
        raise HTTPException(422, "Bearer 토큰은 HTTPS 주소에서만 사용할 수 있습니다.")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    if observation is not None:
        headers["X-Tempera-Check-ID"] = observation["id"]
    request_urls = [row["base_url"]]
    if target.hostname in {"localhost", "127.0.0.1", "::1"}:
        request_urls.append(target._replace(netloc=target.netloc.replace(target.hostname, "host.docker.internal", 1)).geturl())
    try:
        with httpx.Client(trust_env=False, follow_redirects=False, timeout=4.0) as client:
            last_error = None
            for request_url in request_urls:
                try:
                    method = "HEAD"
                    with client.stream(method, request_url, headers=headers) as response:
                        status = response.status_code
                    if status in (405, 501):
                        method = "GET"
                        with client.stream(method, request_url, headers=headers) as response:
                            status = response.status_code
                    last_error = None
                    break
                except httpx.RequestError as exc:
                    last_error = exc
            if last_error is not None:
                raise last_error
            if observation is not None:
                observation.update(method=method, http_status=status, status=f"HTTP {status}",
                    checks=[{"name": label, "state": "관찰" if name in response.headers else "검토",
                             "evidence": "헤더 있음" if name in response.headers else "헤더 없음"}
                            for name, label in (("Content-Security-Policy", "Content-Security-Policy 헤더"),
                                                ("X-Content-Type-Options", "X-Content-Type-Options"))])
    except httpx.TimeoutException:
        raise HTTPException(504, "등록한 웹 주소의 HTTP 응답 시간이 초과됐습니다.") from None
    except (httpx.HTTPError, httpx.InvalidURL, UnicodeError):
        raise HTTPException(502, "등록한 웹 주소에서 HTTP 응답을 받지 못했습니다. 포트와 TLS 인증서를 확인하세요.") from None
    address = target._replace(query="", fragment="").geturl()
    try:
        ips = [str(ipaddress.ip_address(target.hostname))]
    except ValueError:
        ips = []
    return {"id": "registered-endpoint-web-app-" + hashlib.sha256(address.encode()).hexdigest()[:24],
            "name": row["name"], "asset_type": "web-app", "address": address,
            "description": f"{method} · HTTP {status}", "ip_addresses": ips,
            "platform": target.scheme.upper(), "discovery_source": "registered_endpoint"}


def environment_extras(item: dict, reachable: str | None = None) -> dict:
    """What the record says about an environment's agreement, and where its readiness stands (without the platform's own services: those are asked for on the detail page)."""
    now = datetime.now(timezone.utc)
    scope = item.get("scope") or {}
    try:
        port_ranges = scope_rules.parse_ports(str(scope.get("ports") or ""))
    except ValueError:
        port_ranges = []
    checks = readiness_logic.evaluate(item, now, reachable)
    summary = readiness_logic.summarize(checks)
    return {
        "stage": item.get("stage") or "lab",
        "scope": {"allowed": scope.get("allowed", []), "ports": scope.get("ports", ""), "window": scope.get("window"), "notes": scope.get("notes", ""),
                  "host_count": scope_rules.count_hosts(scope.get("allowed", [])), "port_count": scope_rules.port_count(port_ranges)},
        "approval": {**EnvironmentApproval().model_dump(), **(item.get("approval") or {}), "state": readiness_logic.approval_state(item.get("approval"), now)},
        "contacts": item.get("contacts", []), "updated_at": item.get("updated_at"),
        "readiness": {"state": summary["state"], "failed": len(summary["failed"]), "warned": len(summary["warned"]), "blocking": summary["blocking"], "checks": [{"id": item["id"], "status": item["status"]} for item in checks]},
    }
