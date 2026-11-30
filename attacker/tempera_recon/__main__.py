"""Standalone evidence import and one-IP scan entry."""

import argparse
import json
import sqlite3

from . import (
    follow_related_ips,
    import_dns_file,
    import_vm_file,
    pre_assessment_report,
    scan_ip,
)
from .model_client import PROVIDER_OPTIONS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    ingest = commands.add_parser(
        "import-dns", help="import an approved local DNS export"
    )
    report = commands.add_parser("report", help="read one task without the input file")
    vm = commands.add_parser("import-vm", help="import one approved local VM inventory snapshot")
    vm.add_argument("database")
    vm.add_argument("vm_file")
    vm.add_argument("--task-id", required=True)
    vm.add_argument("--seed-vm", required=True)
    vm.add_argument("--propose-scope", action="store_true")
    scan = commands.add_parser("scan-ip", help="resolve one IP or URL and discover linked asset candidates")
    scan.add_argument("seed_ip", help="authorized IP or HTTP(S) URL; one resolved IP receives probes")
    scan.add_argument("--database", default="recon.sqlite")
    scan.add_argument("--task-id", help="defaults to ip:<canonical IP>")
    scan.add_argument("--ports", default="1-65535", help="TCP ports or ranges (default: all)")
    scan.add_argument("--timeout", type=float, default=0.4, help="per-connection seconds")
    scan.add_argument("--workers", type=int, default=256)
    scan.add_argument("--max-names", type=int, default=256, help="maximum discovered names to resolve")
    scan.add_argument("--management-access", choices=("none", "configured"),
                      default="none", help="use configured read-only management sources")
    scan.add_argument("--deny-tool", action="append", default=[],
                      help="deny a named Recon collector; may be repeated")
    scan.add_argument("--deny-capability", action="append", default=[],
                      choices=("active_network", "network_scan", "dns", "management", "local_host"),
                      help="deny a collection capability; may be repeated")
    agent = commands.add_parser("agent-ip", help="selected LLM chooses seed-only Recon scans")
    agent.add_argument("seed_ip")
    agent.add_argument("--database", default="recon-agent.sqlite")
    agent.add_argument("--max-scans", type=int, default=3)
    agent.add_argument("--provider", type=str.lower, choices=PROVIDER_OPTIONS,
                       help="model provider; defaults to TEMPERA_RECON_PROVIDER or ollama")
    agent.add_argument("--model", help="model ID; defaults to environment or provider default")
    agent.add_argument("--base-url", help="provider API base URL; required for LiteLLM unless set in .env")
    follow = commands.add_parser("follow-ip", help="preview or explicitly scan discovered IPs")
    follow.add_argument("database")
    follow.add_argument("--task-id", required=True)
    follow.add_argument("--allow-related-ip-scan", action="store_true")
    selection = follow.add_mutually_exclusive_group()
    selection.add_argument("--follow-ip", action="append", default=[])
    selection.add_argument("--all-related-ips", action="store_true")
    follow.add_argument("--max-depth", type=int, default=1)
    follow.add_argument("--max-targets", type=int, default=32)
    follow.add_argument("--expected-report-ref")
    follow.add_argument("--ports", default="1-65535")
    follow.add_argument("--timeout", type=float, default=0.4)
    follow.add_argument("--workers", type=int, default=256)
    follow.add_argument("--max-names", type=int, default=256)
    follow.add_argument("--management-access", choices=("none", "configured"), default="none")
    follow.add_argument("--deny-tool", action="append", default=[])
    follow.add_argument("--deny-capability", action="append", default=[],
                        choices=("active_network", "network_scan", "dns", "management", "local_host"))
    for sub in (ingest, report):
        sub.add_argument("database")
        sub.add_argument("--task-id", required=True)
    ingest.add_argument("dns_file")
    ingest.add_argument("--seed-ip", required=True)
    args = parser.parse_args()
    try:
        if args.command == "import-dns":
            result = import_dns_file(
                args.database, args.dns_file, task_id=args.task_id, seed_ip=args.seed_ip
            )
        elif args.command == "import-vm":
            result = import_vm_file(args.database, args.vm_file, task_id=args.task_id,
                                    seed_vm=args.seed_vm, propose_scope=args.propose_scope)
        elif args.command == "scan-ip":
            result = scan_ip(args.seed_ip, database=args.database, task_id=args.task_id,
                             ports=args.ports, timeout=args.timeout, workers=args.workers,
                             max_names=args.max_names,
                             management_access=args.management_access,
                             denied_tools=tuple(args.deny_tool),
                             denied_capabilities=tuple(args.deny_capability))
        elif args.command == "agent-ip":
            from .agent import run_recon_agent

            result = run_recon_agent(args.seed_ip, database=args.database,
                                     max_scans=args.max_scans,
                                     provider_name=args.provider, model=args.model,
                                     base_url=args.base_url)
        elif args.command == "follow-ip":
            result = follow_related_ips(
                args.database, task_id=args.task_id,
                allow_related_ip_scan=args.allow_related_ip_scan,
                selected_ips=tuple(args.follow_ip), all_related_ips=args.all_related_ips,
                max_depth=args.max_depth, max_targets=args.max_targets,
                expected_report_ref=args.expected_report_ref,
                ports=args.ports, timeout=args.timeout, workers=args.workers,
                max_names=args.max_names, management_access=args.management_access,
                denied_tools=tuple(args.deny_tool),
                denied_capabilities=tuple(args.deny_capability))
        else:
            result = pre_assessment_report(args.database, task_id=args.task_id)
    except (ValueError, TypeError, KeyError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
