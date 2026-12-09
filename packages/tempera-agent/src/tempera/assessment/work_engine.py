"""Deterministic, in-memory review of previously collected evidence."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from ipaddress import ip_address
from time import monotonic
from typing import Literal

from tempera.assessment.jobs import NormalizedMission, parse_mission
from tempera.assessment.ledger import AssessmentResult
from tempera.assessment.vm_review import VMReview
from tempera.evidence.envelope import EvidenceRef
from tempera.evidence.imported_store import ImportedArtifact
from tempera.runtime.config import DEFAULT_MAX_RUN_SECONDS
from tempera.state.operation import OperationPlan, _asset, _fields, _verified_report


def _text(value):
    if type(value) is not str or not value.strip():
        raise ValueError("expected nonempty text")
    return value


def _array(value):
    if type(value) is not list:
        raise ValueError("expected a list")
    return value


@dataclass(frozen=True, slots=True)
class _Report:
    ref: EvidenceRef
    # One count per relationship backed by at least one validated observation.
    related: tuple[int, ...]
    observation_refs: tuple[EvidenceRef, ...]
    vm_review: VMReview | None = None

    @classmethod
    def snapshot(cls, data: dict, plan: OperationPlan | None) -> _Report:
        if plan is None:
            raise ValueError("pre_report requires a bound operation")
        if type(data) is not dict:
            raise ValueError("expected report data, not a path")
        payload, ref = _verified_report(data, plan.report_ref.to_dict())
        try:
            if payload["initial_target"]["key"]["kind"] == "vm":
                vm = VMReview.from_verified(payload, ref)
                return cls(
                    ref,
                    tuple(len(r.observations) for r in vm.relationships),
                    tuple(row.ref for row in vm.sources),
                    vm,
                )
            counts, observation_refs = cls._relationship_evidence(payload)
        except (KeyError, TypeError, AttributeError, ValueError):
            # Parser diagnostics can include original evidence. Never echo them.
            raise ValueError("invalid stage 3 relationship evidence") from None
        return cls(ref, counts, observation_refs)

    @staticmethod
    def _relationship_evidence(
        payload: dict,
    ) -> tuple[tuple[int, ...], tuple[EvidenceRef, ...]]:
        relations = _array(payload.get("confirmed_relationships", []))
        counts = []
        seen_domains = set()
        observation_refs: dict[str, EvidenceRef] = {}
        assets = {_asset(key) for key in _array(payload["assets"])}
        for relation in relations:
            _fields(relation, set(), {"kind", "domain", "ip", "observations"})
            if "kind" in relation and relation["kind"] != "dns_address":
                raise ValueError("unrelated relationship")
            rows = _array(relation.get("observations", []))
            if not rows:
                counts.append(0)  # An unobserved row makes the inventory incomplete.
                continue
            domain, ip = _asset(relation["domain"]), _asset(relation["ip"])
            if (
                relation["kind"] != "dns_address"
                or domain.kind != "domain"
                or ip.kind != "ip"
                or not {domain, ip} <= assets
                or domain in seen_domains
                or ip != _asset(payload["initial_target"]["key"])
            ):
                raise ValueError("unrelated relationship")
            seen_domains.add(domain)
            for row in rows:
                identity = [
                    _text(payload["task_id"]),
                    _text(row["source_id"]),
                    _text(row["source_record_id"]),
                ]
                encoded = json.dumps(identity, separators=(",", ":")).encode("ascii")
                digest = hashlib.sha256(encoded).hexdigest()
                ref = EvidenceRef("tempera_recon", "dns_observation", digest)
                original = row["original"]
                _fields(original, {"ip", "domain"})
                if (
                    row["ref"] != ref.to_dict()
                    or digest in observation_refs
                    or str(ip_address(_text(original["ip"]))) != ip.identifier
                    or _text(original["domain"]).removesuffix(".").lower()
                    != domain.identifier
                    or datetime.fromisoformat(_text(row["observed_at"])).tzinfo is None
                ):
                    raise ValueError("invalid observation")
                observation_refs[digest] = ref
            counts.append(len(rows))
        return tuple(counts), tuple(observation_refs.values())


@dataclass(frozen=True, slots=True)
class _Artifacts:
    verified: tuple[EvidenceRef, ...]
    missing_reason: str | None

    @classmethod
    def snapshot(
        cls, plan: OperationPlan | None, results: tuple[AssessmentResult, ...]
    ) -> _Artifacts:
        # Keep distinct citations in approval order, not ledger insertion order.
        approved = dict.fromkeys(plan.artifact_refs if plan else ())
        verified = set()
        for result in results:
            if (
                type(result) is not AssessmentResult
                or result.outcome != "integrity_verified"
                or type(result.artifact) is not ImportedArtifact
                or result.ref not in approved
                or result.artifact.envelope.citation != result.ref
            ):
                raise ValueError("expected an approved artifact result")
            verified.add(result.ref)
        reason = None
        if not approved:
            reason = "no_approved_artifacts"
        elif len(verified) != len(approved):
            reason = "missing_verified_artifacts"
        return cls(tuple(ref for ref in approved if ref in verified), reason)


@dataclass(frozen=True, slots=True)
class LocalTask:
    job: int  # one-based input position, never caller-provided text
    kind: Literal[
        "review_report", "summarize_relationships", "review_artifact_integrity", "recheck_finding"
    ]


@dataclass(frozen=True, slots=True)
class LocalResult:
    status: str
    observations: int | None
    relationships: int | None
    source_refs: tuple[EvidenceRef, ...] = ()
    vm_review: VMReview | None = None

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "observations": self.observations,
            "relationships": self.relationships,
            "source_refs": [ref.to_dict() for ref in self.source_refs],
            **(
                {
                    "source_records": [s.to_dict() for s in self.vm_review.sources],
                    "snapshot_source_id": self.vm_review.snapshot_source_id,
                }
                if self.vm_review
                else {}
            ),
        }


@dataclass(frozen=True, slots=True)
class WorkStep:
    task: LocalTask
    result: LocalResult
    decision: str
    origin: int | None = None


@dataclass(slots=True)
class _Job:
    number: int
    key: str = field(repr=False)
    priority: int
    dependencies: tuple[str, ...]
    limit: int | None
    review_kind: str
    used: int = 0
    status: str = "pending"
    blocked_reason: str | None = None
    origin: int | None = None

    def __post_init__(self):
        if self.review_kind not in ("relationships", "artifact_integrity", "finding_recheck") or (
            self.review_kind == "finding_recheck" and self.origin is None
        ):
            self.review_kind = "unsupported"  # Never persist arbitrary config text.
            self.status = "blocked"
            self.blocked_reason = "unsupported_review_kind"


@dataclass(frozen=True, slots=True)
class JobSummary:
    job: int
    priority: int
    depends_on: tuple[int, ...]
    max_action_steps: int | None
    steps_used: int
    status: str
    review_kind: str
    blocked_reason: str | None


@dataclass(frozen=True, slots=True)
class WorkRun:
    reason: str
    steps: tuple[WorkStep, ...]
    report_ref: EvidenceRef | None
    jobs: tuple[JobSummary, ...]
    max_steps: int
    constraint_count: int

    @property
    def vm_review(self) -> VMReview | None:
        return next(
            (s.result.vm_review for s in self.steps if s.result.vm_review), None
        )

    def to_dict(self) -> dict:
        return {
            "reason": self.reason,
            "steps": [
                {
                    "task": asdict(s.task),
                    "result": s.result.to_dict(),
                    "decision": s.decision,
                    **({"origin": s.origin, "reason": "matched_explicit_finding_to_vm"}
                       if s.origin is not None else {}),
                }
                for s in self.steps
            ],
            "report_ref": self.report_ref.to_dict() if self.report_ref else None,
            "max_steps": self.max_steps,
            "constraint_count": self.constraint_count,
            "jobs": [asdict(job) for job in self.jobs],
            **({"vm_review": self.vm_review.to_dict()} if self.vm_review else {}),
        }


def _positive(value):
    if type(value) is not int or value < 1:
        raise ValueError("expected a positive integer limit")
    return value


def _mapping(value):
    if type(value) is not dict:
        raise ValueError("expected a config mapping")
    return value


def _mission_jobs(mission: NormalizedMission) -> dict[str, _Job]:
    return {
        intent.intent_id: _Job(
            n,
            intent.intent_id,
            intent.priority,
            intent.depends_on,
            intent.max_action_steps,
            "relationships" if intent.review_kind is None else intent.review_kind,
        )
        for n, intent in enumerate(mission.intents, 1)
    }


class WorkEngine:
    """Sequential local review. An omitted kind means legacy relationship review.

    Artifact inputs are trusted in-process ledger results, never config records,
    store paths or original bytes. Dispatch only cites their approved references.
    """

    def __init__(
        self,
        config: dict,
        *,
        plan: OperationPlan | None = None,
        pre_report: dict | None = None,
        normalized_mission: NormalizedMission | None = None,
        verified_artifacts: tuple[AssessmentResult, ...] = (),
        recheck: dict | None = None,
        checkpoint: Callable[[str, dict], None] | None = None,
    ):
        if plan is not None and type(plan) is not OperationPlan:
            raise ValueError("expected a validated OperationPlan")
        if _mapping(config).keys() & {
            "operation_plan",
            "pre_report",
            "approval_record",
        }:
            raise ValueError("operation inputs must be supplied separately")
        goal = _mapping(config.get("goal", {}))
        self._goal = _text(goal["description"]) if "description" in goal else None
        self._constraints = tuple(_text(s) for s in _array(goal.get("constraints", [])))
        if plan:
            self._constraints = tuple(
                dict.fromkeys((*self._constraints, *plan.constraints))
            )
            self._goal = plan.goal
        runtime = _mapping(config.get("runtime"))
        self._max_steps = _positive(runtime.get("max_steps"))
        self._seconds = runtime.get("max_run_seconds", DEFAULT_MAX_RUN_SECONDS)
        if self._seconds is None:
            self._seconds = DEFAULT_MAX_RUN_SECONDS
        if (
            type(self._seconds) not in (float, int)
            or not math.isfinite(self._seconds)
            or self._seconds < 0
        ):
            raise ValueError("expected a nonnegative run duration (0 = unbounded)")
        self._deadline = plan.deadline_at if plan else None
        if normalized_mission is None and "mission" in config:
            normalized_mission = parse_mission(config["mission"])
        if normalized_mission is not None:
            self._jobs = _mission_jobs(normalized_mission)
        else:
            _text(self._goal)
            kind = goal.get(
                "review_kind", "relationships"
            )  # Legacy open-text goals review the report.
            self._jobs = {"goal": _Job(1, "goal", 0, (), None, kind)}
        self._artifacts = _Artifacts.snapshot(plan, verified_artifacts)
        self._report = (
            _Report.snapshot(pre_report, plan) if pre_report is not None else None
        )
        self._checkpoint = checkpoint
        self._assignment: LocalTask | None = None
        self._mission = normalized_mission
        self._recheck = recheck
        self._recheck_registered = False
        self._steps: list[WorkStep] = []
        self._reason = "pending"

    def _record_history(self, event: str) -> None:
        if self._checkpoint is None:
            return
        work = self.to_dict()
        # The ledger needs citations and outcomes, not a second inventory store.
        work.pop("vm_review", None)
        for step in work["steps"]:
            step["result"].pop("source_records", None)
            step["result"].pop("snapshot_source_id", None)
        for row, job in zip(work["jobs"], self._jobs.values(), strict=True):
            if job.origin is not None:
                row["origin"] = job.origin
                row["request"] = {"kind": "prior_result", "reason": "matched_explicit_finding_to_vm",
                                  "finding_id": self._recheck["finding_id"]}
            elif self._mission is not None:
                row["request"] = {"kind": "mission_intent", "position": job.number}
            else:
                row["request"] = {"kind": "goal"}
        work["active_assignment"] = (
            {"task": asdict(self._assignment), "sequence": len(self._steps) + 1,
             "handler": self._assignment.kind} if self._assignment else None
        )
        self._checkpoint(event, work)

    def _select(self) -> _Job | None:
        ready = (
            j
            for j in self._jobs.values()
            if j.status in ("pending", "summarize_relationships")
            and all(self._jobs[k].status == "completed" for k in j.dependencies)
        )
        return min(ready, key=lambda j: (-j.priority, j.key), default=None)

    def _assign(self, job: _Job) -> LocalTask:
        job.used += 1
        if job.review_kind == "finding_recheck":
            return LocalTask(job.number, "recheck_finding")
        if job.review_kind == "artifact_integrity":
            return LocalTask(job.number, "review_artifact_integrity")
        return LocalTask(
            job.number,
            "review_report" if job.status == "pending" else "summarize_relationships",
        )

    def _apply_result(self, job: _Job, task: LocalTask, result: LocalResult) -> None:
        job.status = "completed" if task.kind == "recheck_finding" else self._advance(job, result)
        if job.status == "insufficient_data":
            if job.review_kind == "artifact_integrity":
                job.blocked_reason = self._artifacts.missing_reason
            else:
                job.blocked_reason = (
                    "incomplete_relationship_evidence"
                    if self._report
                    else "missing_report"
                )
        self._steps.append(WorkStep(task, result, job.status, job.origin))
        vm = self._report.vm_review if self._report else None
        if (self._recheck and vm and vm.vm_id == self._recheck["vm_id"]
                and not self._recheck_registered and job.review_kind == "relationships"
                and job.status in ("completed", "insufficient_data")):
            key = "@finding"
            while key in self._jobs:
                key += "@"
            self._recheck_registered = True
            self._jobs[key] = _Job(
                len(self._jobs) + 1, key, job.priority, (), 1,
                "finding_recheck", origin=len(self._steps),
            )

    def _advance(self, job: _Job, result: LocalResult) -> str:
        if result.status == "insufficient_data":
            return "insufficient_data"
        if result.status in ("summarized", "integrity_verified"):
            return "completed"
        if len(self._steps) + 1 >= self._max_steps or job.used == job.limit:
            return "budget_exhausted"
        return "summarize_relationships"

    def _stop_reason(self, stop, end):
        if stop is not None:
            try:
                signal = stop()
            except Exception:  # noqa: BLE001 - a broken stop poll must fail closed
                return "stop_error"
            if type(signal) is str and signal in (
                "deadline_exceeded",
                "run_deadline_exceeded",
            ):
                return signal
            if signal == "error":
                return "stop_error"
            if signal is True or (type(signal) is str and signal):
                return "cancelled"
            if signal is not False and signal is not None:
                return "stop_error"
        if monotonic() >= end or (
            self._deadline is not None and datetime.now(UTC) >= self._deadline
        ):
            return "deadline_exceeded"
        return None

    def run(self, *, stop: Callable[[], bool | str | None] | None = None) -> WorkRun:
        if self._reason == "running":
            raise RuntimeError("work engine already running")
        if self._reason != "pending":
            return self._snapshot()
        self._reason = "running"
        end = monotonic() + self._seconds
        self._record_history("registered")
        try:
            while (job := self._select()) is not None:
                reason = self._stop_reason(stop, end)
                if reason is not None:
                    self._reason = reason
                    break
                if len(self._steps) >= self._max_steps:
                    job.status = "budget_exhausted"
                    job.blocked_reason = "global_step_budget_exhausted"
                    continue
                task = self._assign(job)
                self._assignment = task
                self._record_history("assigned")
                self._apply_result(job, task, self._review(task))
                self._assignment = None
                self._record_history("result")
        except (Exception, KeyboardInterrupt) as exc:
            # Persist only the job disposition; the lifecycle owns propagation and publication.
            self._reason = (
                "cancelled" if isinstance(exc, KeyboardInterrupt) else "error"
            )
            for unfinished in self._jobs.values():
                if unfinished.status in ("pending", "summarize_relationships"):
                    unfinished.status = self._reason
                    unfinished.blocked_reason = self._reason
            self._assignment = None
            self._record_history("stopped")
            raise

        for job in self._jobs.values():
            if job.status in ("pending", "summarize_relationships"):
                job.status = "blocked" if self._reason == "running" else self._reason
                if job.status == "blocked":
                    job.blocked_reason = "dependency_not_completed"
                else:
                    job.blocked_reason = self._reason
        if self._reason == "running":
            statuses = {j.status for j in self._jobs.values()}
            self._reason = next(
                (
                    s
                    for s in ("budget_exhausted", "insufficient_data", "blocked")
                    if s in statuses
                ),
                "completed",
            )
        self._record_history("settled")
        return self._snapshot()

    def _review(self, task: LocalTask) -> LocalResult:
        # Closed set of local handlers. Neither the report nor the job objective
        # supplies a callable, import path, or next task.
        if task.kind == "review_report":
            return self.review_report(task)
        if task.kind == "summarize_relationships":
            return self.summarize_relationships(task)
        if task.kind == "review_artifact_integrity":
            return self.review_artifact_integrity(task)
        if task.kind == "recheck_finding" and self._report and self._report.vm_review and self._recheck:
            from tempera.assessment.findings import member_decision

            outcome, refs = member_decision(self._report.vm_review.to_dict(),
                                            self._recheck["kind"], self._recheck["identifier"])
            return LocalResult(outcome, None, None, tuple(EvidenceRef.from_dict(ref) for ref in refs))
        raise ValueError("unknown local task kind")

    def review_artifact_integrity(self, _task: LocalTask) -> LocalResult:
        return LocalResult(
            "insufficient_data"
            if self._artifacts.missing_reason
            else "integrity_verified",
            None,
            None,
            self._artifacts.verified,
        )

    def review_report(self, _task: LocalTask) -> LocalResult:
        if self._report is None:
            return LocalResult("insufficient_data", None, None)
        counts = self._report.related

        if not counts or not all(counts):
            return LocalResult(
                "insufficient_data",
                sum(counts),
                sum(bool(n) for n in counts),
                (self._report.ref,),
                self._report.vm_review,
            )
        return LocalResult(
            "reviewed", sum(counts), None, (self._report.ref,), self._report.vm_review
        )

    def summarize_relationships(self, _task: LocalTask) -> LocalResult:
        if (
            self._report is None
            or not self._report.related
            or not all(self._report.related)
        ):
            raise ValueError("relationship summary requires observed inventory")
        counts = self._report.related
        return LocalResult(
            "summarized",
            sum(counts),
            len(counts),
            (self._report.ref, *self._report.observation_refs),
        )

    def _snapshot(self) -> WorkRun:
        jobs = tuple(
            JobSummary(
                j.number,
                j.priority,
                tuple(self._jobs[k].number for k in j.dependencies),
                j.limit,
                j.used,
                j.status,
                j.review_kind,
                j.blocked_reason,
            )
            for j in self._jobs.values()
        )
        return WorkRun(
            self._reason,
            tuple(self._steps),
            self._report.ref if self._report else None,
            jobs,
            self._max_steps,
            len(self._constraints),
        )

    def to_dict(self) -> dict:
        return self._snapshot().to_dict()
