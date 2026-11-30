"""Provider-neutral, evidence-bound discovery from one IP only."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .model_client import ModelClient
from .policy import ReconPolicy
from .scan import _ports, _target_ip, scan_ip

_MAX_SCANS = 3
_SYSTEM = (
    "You are the Tempera Recon agent. The next user message contains only one "
    "authorized seed IP. Your task is to identify assets related to that IP "
    "using the provided read-only discovery tool and its actual results. "
    "Choose port sets yourself, call scan_seed to gather evidence, and decide "
    "whether a further seed-only scan is useful. Never invent assets or claim "
    "that an unobserved VM, container, host, or network does not exist. "
    "Never request a scan of another IP. Registration of an observed address "
    "does not authorize probing it. Management credentials are unavailable in "
    "this experiment. Distinguish observations from hypotheses and state exact "
    "coverage limits. When finished, summarize in Korean."
)
_TOOLS = [{
    "type": "function",
    "function": {
        "name": "scan_seed",
        "description": (
            "Scan only the supplied seed IP's selected TCP ports. Returns "
            "service, DNS, TLS, HTTP, local route/neighbor and management "
            "coverage observations. Does not probe any discovered IP."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "ports": {"type": "string", "description":
                          "TCP ports or ranges, e.g. 22,80,443,8000-8100 or 1-65535"}
            },
            "required": ["ports"],
            "additionalProperties": False,
        },
    },
}]


def _parse_arguments(value: Any) -> str:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError as exc:
            raise ValueError("invalid model tool arguments") from exc
    if not isinstance(value, dict) or set(value) != {"ports"}:
        raise ValueError("model may only choose seed TCP ports")
    ports = value["ports"]
    _ports(ports)
    return ports


def _evidence(report: dict) -> dict:
    """Keep the whole asset list while omitting database internals and hashes."""
    return {
        "seed": report["initial_target"]["key"],
        "scan": report.get("scan"),
        "registered_assets": [
            {"key": item["key"], "observed_via": item["observed_via"]}
            for item in report.get("registered_assets", [])
        ],
        "observed_services": report.get("observed_services", []),
        "candidate_relationships": [
            {"kind": item["kind"], "from": item["from"], "to": item["to"],
             "via": item["via"]} for item in report.get("candidate_relationships", [])
        ],
        "management_inventory": report.get("management_inventory"),
        "inventory_coverage": report.get("inventory_coverage", []),
        "source_coverage": report.get("source_coverage", []),
        "unconfirmed": report.get("unconfirmed", {}),
        "counts": report["counts"],
    }


def run_recon_agent(
    seed_ip: str, *, database: str | Path, provider: Any | None = None,
    provider_name: str | None = None, model: str | None = None,
    base_url: str | None = None, max_scans: int = _MAX_SCANS,
) -> dict:
    """Let a configured model choose seed-only scans; retain real evidence."""
    ip, _hostname = _target_ip(seed_ip, ReconPolicy())
    if not 1 <= max_scans <= 5:
        raise ValueError("max_scans must be 1-5")
    provider = provider or ModelClient(provider=provider_name, model=model,
                                       base_url=base_url)
    messages = [{"role": "system", "content": _SYSTEM},
                {"role": "user", "content": ip}]
    scans = []
    decisions = []
    model_responses = []
    final_text = ""
    for _ in range(max_scans + 2):
        response = provider.generate_messages(messages=messages, tools=_TOOLS,
                                              thinking=False, max_tokens=2048)
        if response.provider != provider.provider or not response.model:
            raise ValueError("Recon agent received an unexpected model response")
        model_responses.append({"provider": response.provider, "model": response.model,
                                "finish_reason": response.finish_reason,
                                "tool_calls": len(response.tool_calls)})
        if not response.tool_calls:
            final_text = response.content
            break
        calls = []
        for call in response.tool_calls:
            arguments = call.arguments
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except ValueError:
                    pass
            calls.append({"name": call.name, "arguments": arguments,
                          "call_id": call.call_id})
        messages.append({"role": "assistant", "content": response.content,
                         "tool_calls": calls,
                         "provider_output": response.raw_output})
        for call in response.tool_calls:
            if call.name != "scan_seed":
                decision = {"tool": call.name, "status": "rejected_unknown_tool"}
                result = {"error": "unknown tool"}
            else:
                try:
                    ports = _parse_arguments(call.arguments)
                    if len(scans) >= max_scans:
                        decision = {"tool": "scan_seed", "ports": ports,
                                    "status": "budget_exhausted"}
                        result = {"error": "scan budget exhausted"}
                    else:
                        report = scan_ip(ip, database=database, ports=ports,
                                         management_access="none")
                        scans.append(report)
                        decision = {"tool": "scan_seed", "ports": ports,
                                    "status": "executed",
                                    "report_ref": report["report_ref"]}
                        result = _evidence(report)
                except (ValueError, OSError) as exc:
                    decision = {"tool": "scan_seed", "status": "rejected_or_failed",
                                "reason": type(exc).__name__}
                    result = {"error": "invalid request or collection failed"}
            decisions.append(decision)
            messages.append({"role": "tool", "tool_name": call.name,
                             "tool_call_id": call.call_id,
                             "content": json.dumps(result, ensure_ascii=False)})
    return {
        "provider": provider.provider, "model": provider.model,
        "seed_ip": ip, "requested_target": seed_ip,
        "resolved_hostname": _hostname, "initial_user_message": ip,
        "decisions": decisions,
        "model_responses": model_responses,
        "model_summary": final_text,
        "scan_reports": scans,
        "status": "completed" if final_text else "model_stopped_without_summary",
    }
