"""Run context and public compatibility artifacts for config-based local reviews."""

from __future__ import annotations

import json
import math
import re
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic

from tempera.assessment.jobs import mission_record, parse_mission
from tempera.assessment.lifecycle import OperationLifecycle
from tempera.evidence.gateway_correlation import GatewayCorrelationSummary
from tempera.evidence.redaction import redact, redact_text
from tempera.executor.request_budget import RequestBudget
from tempera.policy.open_ended_summary import OpenEndedAssessmentSummary
from tempera.report.report_writer import render_report
from tempera.runtime.assessment_binding import bound_config
from tempera.runtime.config import (
    DEFAULT_MAX_RUN_SECONDS,
    build_initial_state,
    generate_run_id,
    inventory_target,
    load_config,
    resolve_execution_profile,
    run_seconds_or_unbounded,
)
from tempera.state.agent_state import AgentState
from tempera.state.operation import _verified_report


def _session_metadata(sessions):
    """Collect only redaction inputs and public labels; never open an HTTP session."""
    if not isinstance(sessions, dict):
        raise ValueError("runtime.http_sessions must be a mapping")  # noqa: TRY004 - config schema error
    secrets = set()
    for ref, session in sessions.items():
        if not isinstance(ref, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", ref):
            raise ValueError("invalid session reference")
        if not isinstance(session, dict):
            raise ValueError("each runtime.http_sessions entry must be a mapping")  # noqa: TRY004 - config schema error
        headers, cookies = session.get("headers") or {}, session.get("cookies") or {}
        if not isinstance(headers, dict) or not isinstance(cookies, dict):
            raise ValueError("session headers and cookies must be mappings")  # noqa: TRY004 - config schema error
        for value in headers.values():
            if not isinstance(value, str):
                raise ValueError("session headers must have string values")  # noqa: TRY004 - config schema error
            secrets.add(value)
            if value.lower().startswith("bearer "):
                secrets.add(value[7:])
        for spec in cookies.values():
            value = spec.get("value") if isinstance(spec, dict) else spec
            if not isinstance(value, str):
                raise ValueError("session cookies must have string values")  # noqa: TRY004 - config schema error
            secrets.add(value)
    secrets.discard("")
    refs = sorted(ref for ref in sessions if not any(s in ref for s in secrets))
    return refs, tuple(sorted(secrets, key=lambda s: (-len(s), s)))


class _LocalState(AgentState):
    """The CLI serializes the returned state directly, not final_state.json."""

    def to_dict(self):
        return redact(super().to_dict(), known_secrets=self._known_secrets)


def _vm_review_lines(work):
    review = work.get("vm_review")
    if review is None:
        return []
    vm = review["vm_id"]
    complete = review["complete_kinds"]
    observed = dict.fromkeys(r["kind"] for r in review["relationships"])
    result = next(step["result"] for step in work["steps"] if "snapshot_source_id" in step["result"])
    lines = [
        f"VM inventory review: {vm}",
        f"  Snapshot source_id={result['snapshot_source_id']}",
        f"  Report reference: {json.dumps(review['report_ref'], sort_keys=True)}",
        f"  Unconfirmed categories: {', '.join(review['unconfirmed']) or 'none'}",
        f"  Observed without complete enumeration: {', '.join(k for k in observed if k not in complete) or 'none'}",
        f"  Source-declared complete categories: {', '.join(complete) or 'none'}",
    ]
    rows = {row["ref"]["record_id"]: row for row in result["source_records"]}
    if not review["relationships"]:
        lines.append("  No confirmed VM/member pairs in this export.")
    for rel in review["relationships"]:
        lines.append(f"  {vm} contains {rel['kind']} {rel['identifier']}")
        for ref in rel["source_refs"]:
            row = rows[ref["record_id"]]
            lines.append(f"    source_id={row['source_id']} source_record_id={row['source_record_id']} "
                         f"observed_at={row['observed_at'] or 'unknown'} ref={json.dumps(ref, sort_keys=True)}")
    return lines


class LocalRun:
    def __init__(
        self, config, *, mission, operation_plan, pre_report, offline_roe_decision, normalized_mission=None, recheck=None
    ):
        if pre_report is not None and operation_plan is None:
            raise ValueError("pre_report requires a bound operation")
        self.config = deepcopy(load_config(config))
        has_mission = "mission" in self.config
        if mission is not None and mission is not has_mission:
            raise ValueError("mission flag must match the config's mission section")
        if operation_plan is not None:
            self.config = bound_config(
                self.config, operation_plan, offline_roe_decision
            )
        elif offline_roe_decision is not None:
            raise ValueError("offline decision requires a bound operation")
        parsed = parse_mission(self.config["mission"]) if has_mission else None
        if normalized_mission is not None and normalized_mission != parsed:
            raise ValueError("inspected mission does not match configuration")
        self._mission = parsed if normalized_mission is None else normalized_mission
        target = inventory_target(self.config)
        if target is not None:
            if operation_plan is None or pre_report is None:
                raise ValueError("local inventory requires an approved VM report")
            payload, _ = _verified_report(pre_report, operation_plan.report_ref.to_dict())
            if payload.get("initial_target", {}).get("key") != target.to_dict() or operation_plan.http_reads:
                raise ValueError("local VM must match the approved report seed and have no HTTP approvals")
        self.state = _LocalState(**vars(build_initial_state(self.config, local_inventory=True)))
        self.state.operation_plan = operation_plan
        self._pre_report = deepcopy(pre_report)
        self.execution_profile = resolve_execution_profile(self.config)
        runtime = self.config["runtime"]
        configured_seconds = runtime.get("max_run_seconds", DEFAULT_MAX_RUN_SECONDS)
        if configured_seconds is None:
            configured_seconds = DEFAULT_MAX_RUN_SECONDS
        if (
            type(configured_seconds) not in (int, float)
            or not math.isfinite(configured_seconds)
            or configured_seconds < 0
        ):
            raise ValueError("runtime.max_run_seconds must be a finite nonnegative number")
        self.max_run_seconds = run_seconds_or_unbounded(configured_seconds)
        refs, self._secrets = _session_metadata(runtime.get("http_sessions", {}))
        self.state.available_session_refs = refs
        self.state._known_secrets = self._secrets
        budget = runtime.get("request_budget", {})
        self.state.request_budget = RequestBudget(
            **{
                k: budget.get(k, default)
                for k, default in (
                    ("max_requests", 100),
                    ("max_requests_per_host", 50),
                    ("min_interval_seconds", 0),
                    ("max_retries", 0),
                    ("retry_backoff_seconds", 0.25),
                    ("max_retry_delay_seconds", 8),
                )
            }
        ).snapshot()
        self.recheck = recheck
        self.run_id = recheck["run_id"] if recheck else generate_run_id()
        self.run_dir = OperationLifecycle.allocate_run_directory(
            Path(runtime.get("artifact_dir") or ".run_results"), self.run_id
        )
        self.lifecycle = OperationLifecycle(self.run_dir, operation_plan)
        self.assessment_ledger = self.lifecycle.ledger
        self._work_summary = ""

    def run(self, *, artifact_store=None):
        end = monotonic() + self.max_run_seconds
        plan = self.lifecycle.plan

        def poll():
            if (
                plan
                and plan.deadline_at
                and datetime.now(UTC) >= plan.deadline_at
                or monotonic() >= end
            ):
                return "deadline_exceeded"
            return None

        return self.lifecycle._run_work(
            self,
            artifact_store=artifact_store,
            poll=poll,
            local_inputs=True,
            normalized_mission=self._mission,
        )

    def _write_json(self, filename, payload):
        path = self.run_dir / filename
        tmp = path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(
                redact(payload, known_secrets=self._secrets),
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        tmp.replace(path)

    def _save_work_results(self, work, reason):
        self._write_json("work-results.json", work)
        lines = [f"\nLocal work outcome: {work['reason']}"]
        for job in work["jobs"]:
            lines.append(
                f"Job {job['job']}: {job['status']} ({job['steps_used']} steps); "
                f"depends_on={list(job['depends_on'])}; blocked_reason={job['blocked_reason'] or 'none'}"
            )
        for step in work["steps"]:
            task, result = step["task"], step["result"]
            refs = result.get("source_refs", [])
            sources = (
                ", ".join(json.dumps(ref, sort_keys=True) for ref in refs) or "none"
            )
            lines.append(
                f"  Job {task['job']} / {task['kind']}: {result['status']}; "
                f"observations={result['observations']}, relationships={result['relationships']}; "
                f"sources: {sources}"
            )
        lines.extend(_vm_review_lines(work))
        self._work_summary = "\n".join(lines) + "\n"
        if self._mission is not None:
            self._write_json("mission.json", mission_record(
                self._mission, run_id=self.run_id, work=work, reason=reason, action_steps=0,
            ))

    def _save_artifacts(self):
        summary = OpenEndedAssessmentSummary()
        # A configured log is not an approved review input. Do not even stat it.
        gateway = GatewayCorrelationSummary()
        self._write_json(
            "final_state.json",
            {
                **self.state.to_dict(),
                "open_ended_assessment_summary": summary.to_dict(),
                "gateway_correlation_summary": gateway.to_dict(),
            },
        )
        report = render_report(
            self.state,
            planner_mode="offline_review",
            execution_profile=self.execution_profile,
            open_ended_assessment_summary=summary,
            gateway_correlation_summary=gateway,
            known_secrets=self._secrets,
            execution_evidence=(),
            evidence_accounting_complete=True,
        )
        return redact_text(report + self._work_summary, self._secrets)
