"""Explicit, bounded follow-up scans of IPs discovered from one seed."""

from __future__ import annotations

import sqlite3
from collections import deque
from pathlib import Path

from .assets import pre_assessment_report
from .importers import _address, _id
from .policy import ReconPolicy
from .report import _ref
from .scan import _ports, scan_ip


def _ip_candidates(report: dict) -> list[str]:
    seed = report["initial_target"]["key"]
    if seed["kind"] != "ip":
        raise ValueError("follow-up requires an IP-seeded recon report")
    return sorted({
        _address(row["key"]["identifier"])
        for row in report.get("candidates", [])
        if row["key"]["kind"] == "ip" and row["key"]["identifier"] != seed["identifier"]
    })


def _candidate_details(report: dict, ip: str) -> dict:
    for row in report.get("registered_assets", []):
        if row["key"] == {"kind": "ip", "identifier": ip}:
            return {"observed_via": list(row.get("observed_via", [])),
                    "evidence_refs": list(row.get("evidence_refs", []))}
    return {"observed_via": [], "evidence_refs": []}


def _merge(reports: list[dict], field: str) -> list[dict]:
    """Keep every source reference when the same asset or edge recurs."""
    merged: dict[tuple, dict] = {}
    for report in reports:
        for row in report.get(field, []):
            if field == "registered_assets":
                key = (row["key"]["kind"], row["key"]["identifier"])
                label = "observed_via"
            else:
                key = (row["kind"], row["from"]["kind"], row["from"]["identifier"],
                       row["to"]["kind"], row["to"]["identifier"])
                label = "via"
            item = merged.setdefault(key, {**row, label: [], "evidence_refs": []})
            for value in row[label]:
                if value not in item[label]:
                    item[label].append(value)
            for ref in row["evidence_refs"]:
                if ref not in item["evidence_refs"]:
                    item["evidence_refs"].append(ref)
    return [{**merged[key],
             "observed_via" if field == "registered_assets" else "via":
                 sorted(merged[key]["observed_via" if field == "registered_assets" else "via"])}
            for key in sorted(merged)]


def follow_related_ips(
    database: str | Path,
    *,
    task_id: str,
    allow_related_ip_scan: bool = False,
    selected_ips: tuple[str, ...] = (),
    all_related_ips: bool = False,
    max_depth: int = 1,
    max_targets: int = 32,
    expected_report_ref: dict | str | None = None,
    ports: str = "1-65535",
    timeout: float = 0.4,
    workers: int = 256,
    max_names: int = 256,
    management_access: str = "none",
    denied_tools: tuple[str, ...] = (),
    denied_capabilities: tuple[str, ...] = (),
) -> dict:
    """Preview candidates or scan only explicitly authorized related IPs."""
    task_id = _id(task_id, "task_id")
    if type(allow_related_ip_scan) is not bool or type(all_related_ips) is not bool:
        raise ValueError("follow-up switches must be boolean")
    if type(max_depth) is not int or not 1 <= max_depth <= 16:
        raise ValueError("max_depth must be 1-16")
    if type(max_targets) is not int or not 1 <= max_targets <= 4096:
        raise ValueError("max_targets must be 1-4096")
    if all_related_ips and selected_ips:
        raise ValueError("choose either selected IPs or all related IPs")
    if not allow_related_ip_scan and (selected_ips or all_related_ips):
        raise ValueError("related IP scanning requires allow_related_ip_scan")
    if management_access not in {"none", "configured"}:
        raise ValueError("management_access must be 'none' or 'configured'")
    _ports(ports)
    ReconPolicy(frozenset(denied_tools), frozenset(denied_capabilities))
    if not 0.05 <= timeout <= 10 or not 1 <= workers <= 512 or not 1 <= max_names <= 4096:
        raise ValueError("invalid scan limits")

    root = pre_assessment_report(database, task_id=task_id)
    expected = (root["report_ref"]["record_id"] if isinstance(expected_report_ref, str)
                else root["report_ref"])
    if expected_report_ref is not None and expected_report_ref != expected:
        raise ValueError("root report changed since candidate review")
    seed = root["initial_target"]["key"]["identifier"]
    first = _ip_candidates(root)
    selected = sorted({_address(ip) for ip in selected_ips})
    if set(selected) - set(first):
        raise ValueError("selected IP is not a discovered candidate")
    if allow_related_ip_scan and not (selected or all_related_ips):
        raise ValueError("select IPs or all related IPs")

    decisions = {ip: {"ip": ip, "depth": 1, **_candidate_details(root, ip),
                      "decision": "not_selected" if allow_related_ip_scan else "pending"}
                 for ip in first}
    queue = deque((ip, 1, seed) for ip in (first if all_related_ips else selected))
    reports = [root]
    scanned = {seed}
    targets = []
    attempted = 0
    while queue:
        ip, depth, parent = queue.popleft()
        if ip in scanned:
            continue
        if attempted >= max_targets:
            decisions[ip] = {**decisions[ip], "decision": "limit_reached"}
            for remaining, _, _parent in queue:
                decisions[remaining] = {**decisions[remaining],
                                        "decision": "limit_reached"}
            break
        child_task = f"{task_id}|follow:{ip}"
        attempted += 1
        try:
            child = scan_ip(
                ip, database=database, task_id=child_task, ports=ports,
                timeout=timeout, workers=workers, max_names=max_names,
                management_access=management_access, denied_tools=denied_tools,
                denied_capabilities=denied_capabilities,
            )
        except (OSError, ValueError, sqlite3.Error):
            scanned.add(ip)
            decisions[ip] = {**decisions[ip], "decision": "failed",
                             "reason": "scan_failed"}
            continue
        scanned.add(ip)
        reports.append(child)
        targets.append({"ip": ip, "depth": depth, "parent_ip": parent,
                        "task_id": child_task, "report_ref": child["report_ref"],
                        "managed_assets": child["counts"].get("managed_assets", 0)})
        decisions[ip] = {**decisions[ip], "decision": "scanned"}
        for linked in _ip_candidates(child):
            if linked in scanned or linked in decisions:
                continue
            decisions[linked] = {"ip": linked, "depth": depth + 1,
                                 **_candidate_details(child, linked),
                                 "decision": ("depth_limit" if all_related_ips
                                              and depth >= max_depth else "not_selected")}
            if all_related_ips and depth < max_depth:
                queue.append((linked, depth + 1, ip))
    assets = _merge(reports, "registered_assets")
    relationships = _merge(reports, "candidate_relationships")
    result = {
        "version": 1,
        "root_task_id": task_id,
        "root_report_ref": root["report_ref"],
        "allow_related_ip_scan": allow_related_ip_scan,
        "selection": "all" if all_related_ips else "per_ip",
        "max_depth": max_depth,
        "max_targets": max_targets,
        "candidates": [decisions[ip] for ip in sorted(decisions)],
        "targets": targets,
        "registered_assets": assets,
        "candidate_relationships": relationships,
        "counts": {"scanned_related_ips": len(targets),
                   "attempted_related_ips": attempted,
                   "failed_related_ips": sum(row["decision"] == "failed"
                                             for row in decisions.values()),
                   "registered_assets": len(assets),
                   "managed_assets": sum(report["counts"].get("managed_assets", 0)
                                         for report in reports)},
    }
    result["report_ref"] = _ref("recon_follow_report", result)
    return result
