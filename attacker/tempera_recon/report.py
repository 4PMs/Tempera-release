"""Versioned pre-assessment projection. A DNS observation is not an authorization."""

import hashlib
import json

from .collector_contract import (
    asset_key,
    inventory_coverage,
    relation_kind,
    source_name,
)


def _ref(kind, identity):
    encoded = json.dumps(identity, sort_keys=True, separators=(",", ":")).encode(
        "ascii"
    )
    return {
        "package": "tempera_recon",
        "record_kind": kind,
        "record_id": hashlib.sha256(encoded).hexdigest(),
    }


MEMBER_KINDS = ("guest_os", "app", "service", "container")


def build_vm_report(task_id, source, vm_id, complete, rows, propose_scope):
    vm = {"kind": "vm", "identifier": vm_id}
    edges = {}
    count = 0
    for row in rows:
        key = (row["kind"], row["identifier"])
        if key not in edges:
            edges[key] = {
                "kind": "vm_contains",
                "vm": vm,
                "member": {"kind": key[0], "identifier": key[1]},
                "observations": [],
            }
        record = row["record_id"]
        edges[key]["observations"].append(
            {
                "source_id": source,
                "source_record_id": record,
                "original": {**dict(row), "vm_id": vm_id},
                "observed_at": row["observed_at"],
                "ref": _ref("vm_observation", [task_id, source, record]),
            }
        )
        count += 1
    members = [edge["member"] for edge in edges.values()]
    covered = set(complete) | {member["kind"] for member in members}
    report = {
        "version": 1,
        "task_id": task_id,
        "snapshot": {"task_id": task_id, "source_id": source},
        "complete_kinds": complete,
        "initial_target": {"key": vm, "original": vm_id},
        "assets": members + [vm],
        "confirmed_relationships": list(edges.values()),
        "candidates": [{"key": key, "approval_required": True} for key in members]
        if propose_scope
        else [],
        "unconfirmed": {kind: "미확인" for kind in MEMBER_KINDS if kind not in covered},
        "counts": {
            "assets": len(members) + 1,
            "relationships": len(edges),
            "observations": count,
        },
    }
    report["report_ref"] = _ref("pre_assessment_report", report)
    return report


def build_report(task_id, seed_ip, seed_original, rows, *, scan_rows=(), scan_meta=None):
    ip = {"kind": "ip", "identifier": seed_ip}
    grouped = {}
    for row in rows:
        domain = row["domain_key"]
        source, record = row["source_id"], row["record_id"]
        grouped.setdefault(domain, []).append(
            {
                "source_id": source,
                "source_record_id": record,
                "ref": _ref("dns_observation", [task_id, source, record]),
                "original": {"ip": row["ip"], "domain": row["domain"]},
                "observed_at": row["observed_at"],
            }
        )
    domains = [{"kind": "domain", "identifier": name} for name in sorted(grouped)]
    report = {
        "version": 1,
        "task_id": task_id,
        "initial_target": {"key": ip, "original": seed_original},
        "assets": domains + [ip],
        "confirmed_relationships": [
            {
                "kind": "dns_address",
                "domain": key,
                "ip": ip,
                "observations": grouped[key["identifier"]],
            }
            for key in domains
        ],
        "candidates": [{"key": key, "approval_required": True} for key in domains],
        "unconfirmed": {"vm_internals": "미확인"},
        "counts": {
            "assets": len(domains) + 1,
            "relationships": len(domains),
            "observations": sum(map(len, grouped.values())),
        },
    }
    if scan_rows:
        observations = []
        candidate_keys = {(key["kind"], key["identifier"]) for key in report["assets"]}
        services = {}
        links = {}
        registrations = {}
        managed_assets = []
        management_inventories = []
        source_coverage = []
        inventory_coverage_rows = []

        def register(key, via, evidence=None):
            identity = key["kind"], key["identifier"]
            item = registrations.setdefault(identity, {
                "key": key, "observed_via": set(), "evidence_refs": [],
            })
            item["observed_via"].update(via)
            if evidence is not None and evidence not in item["evidence_refs"]:
                item["evidence_refs"].append(evidence)

        register(ip, ["explicit_seed"])
        for name, evidence_rows in grouped.items():
            for evidence_row in evidence_rows:
                register({"kind": "domain", "identifier": name},
                         ["dns_address"], evidence_row["ref"])

        def link(kind, origin, target, via, evidence):
            identity = (kind, origin["kind"], origin["identifier"],
                        target["kind"], target["identifier"])
            edge = links.setdefault(identity, {
                "kind": kind, "from": origin, "to": target,
                "via": set(), "evidence_refs": [],
            })
            edge["via"].update(via)
            if evidence not in edge["evidence_refs"]:
                edge["evidence_refs"].append(evidence)

        for row in scan_rows:
            kind, value = row["kind"], row["value"]
            details = json.loads(row["details"])
            ref = _ref("scan_observation", [task_id, row["source_id"], row["record_id"]])
            observations.append({
                "source_id": row["source_id"],
                "source_record_id": row["record_id"],
                "kind": kind,
                "value": value,
                "details": details,
                "observed_at": row["observed_at"],
                "ref": ref,
            })
            if kind == "discovered_name":
                candidate_keys.add(("domain", value))
                target = {"kind": "domain", "identifier": value}
                register(target, details.get("via", []), ref)
                link("observed_name", ip, target, details.get("via", []), ref)
            elif kind == "linked_ip":
                candidate_keys.add(("ip", value))
                target = {"kind": "ip", "identifier": value}
                register(target, details.get("via", []), ref)
                for via in details.get("via", []):
                    if via.startswith("dns:"):
                        origin = {"kind": "domain", "identifier": via[4:]}
                        link("resolves_to", origin, target, [via], ref)
                    else:
                        link("observed_ip_reference", ip, target, [via], ref)
            elif kind == "tcp_open":
                port = int(value)
                services[port] = {"protocol": "tcp", "port": port, "ip": seed_ip}
                service_key = {"kind": "service", "identifier": f"{seed_ip}:tcp:{port}"}
                register(service_key, ["tcp_open"], ref)
                link("service_on_ip", ip, service_key, ["tcp_open"], ref)
            elif kind == "http_response":
                port = int(value)
                service = services.setdefault(
                    port, {"protocol": "tcp", "port": port, "ip": seed_ip}
                )
                service["application"] = "https" if details.get("tls") else "http"
                service["http_status"] = details["status"]
                if details.get("server"):
                    service["server"] = details["server"]
                if details.get("title"):
                    service["title"] = details["title"]
                register({"kind": "service", "identifier": f"{seed_ip}:tcp:{port}"},
                         ["http_response"], ref)
            elif kind == "management_inventory":
                management_inventories.append({**details, "evidence_ref": ref})
                if not details.get("complete"):
                    report["unconfirmed"]["managed_assets"] = "미확인"
            elif kind == "source_coverage":
                source_coverage.append({"tool": value, **details, "evidence_ref": ref})
                report["unconfirmed"][value] = "미확인"
            elif kind == "inventory_coverage":
                coverage = inventory_coverage(value, details)
                inventory_coverage_rows.append({**coverage, "evidence_ref": ref})
                if not coverage["complete"]:
                    report["unconfirmed"][f"{coverage['asset_kind']}:{coverage['scope']}"] = "미확인"
            elif kind == "asset_observation":
                asset = asset_key({"kind": details.get("asset_kind"),
                                   "identifier": value})
                register(asset, [source_name(details.get("source"))], ref)
            elif kind == "relationship_observation":
                origin = asset_key(details.get("from"))
                target = asset_key(details.get("to"))
                via = [source_name(details.get("source"))]
                register(origin, via, ref)
                register(target, via, ref)
                link(relation_kind(value), origin, target, via, ref)
            elif kind == "managed_asset":
                node = ({"kind": "management_node",
                         "identifier": (f"{seed_ip}/{details['source']}/{details['node']}"
                                        if details.get("adapter") else
                                        f"{seed_ip}/{details['node']}")}
                        if details.get("node") else None)
                asset = {"kind": details["kind"], "identifier": value}
                via = [details["source"]]
                managed_assets.append({"key": asset, "node": node,
                                       "source": details["source"],
                                       "adapter": details.get("adapter"),
                                       "name": details["name"],
                                       "status": details["status"],
                                       "evidence_ref": ref})
                register(asset, via, ref)
                if node:
                    register(node, via, ref)
                    link("inventory_node", ip, node, via, ref)
                    link("contains_asset", node, asset, via, ref)
                else:
                    link("inventory_asset", ip, asset, via, ref)
            elif kind in ("wifi_gateway", "wifi_neighbor"):
                candidate_keys.add(("ip", value))
                target = {"kind": "ip", "identifier": value}
                register(target, [kind], ref)
                link("default_gateway" if kind == "wifi_gateway" else "wifi_neighbor",
                     ip, target, [details["source"]], ref)
            elif kind == "wifi_gateway_coverage":
                report["unconfirmed"]["gateway_downstream_assets"] = "미확인"
            elif kind == "coverage":
                register(ip, ["tcp_scan"], ref)
        ordered = sorted(candidate_keys - {("ip", seed_ip)})
        report["assets"] = [
            {"kind": kind, "identifier": identifier} for kind, identifier in ordered
        ] + [ip]
        report["candidates"] = [
            {"key": {"kind": kind, "identifier": identifier}, "approval_required": True}
            for kind, identifier in ordered
        ]
        report["scan_observations"] = observations
        report["source_coverage"] = source_coverage
        report["inventory_coverage"] = inventory_coverage_rows
        report["observed_services"] = [services[port] for port in sorted(services)]
        report["registered_assets"] = [
            {**registrations[key], "observed_via": sorted(registrations[key]["observed_via"])}
            for key in sorted(registrations)
        ]
        report["candidate_relationships"] = [
            {**edge, "via": sorted(edge["via"])} for edge in links.values()
        ]
        report["scan"] = scan_meta
        if management_inventories:
            report["management_inventories"] = management_inventories
            report["management_inventory"] = (
                management_inventories[0] if len(management_inventories) == 1 else {
                    "source": "management_sources",
                    "status": ("complete" if all(item["complete"] for item in
                                             management_inventories) else "partial"),
                    "complete": all(item["complete"] for item in management_inventories),
                    "asset_count": len({(item["key"]["kind"], item["key"]["identifier"])
                                        for item in managed_assets}),
                    "sources": len(management_inventories),
                }
            )
            report["managed_assets"] = managed_assets
        report["counts"]["assets"] = len(report["assets"])
        report["counts"]["scan_observations"] = len(observations)
        report["counts"]["open_tcp_ports"] = len(services)
        report["counts"]["registered_assets"] = len(registrations)
        report["counts"]["candidate_relationships"] = len(links)
        report["counts"]["managed_assets"] = sum(
            row["kind"] == "managed_asset" for row in observations
        )
    report["report_ref"] = _ref("pre_assessment_report", report)
    return report
