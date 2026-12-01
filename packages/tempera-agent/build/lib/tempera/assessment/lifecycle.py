"""Local operation accounting. A plan is a restriction, never a proposal source."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

from tempera.assessment.ledger import AssessmentLedger
from tempera.assessment.output_paths import local_output_path
from tempera.evidence.imported_store import ImportedEvidenceStore
from tempera.evidence.redaction import redact
from tempera.runtime.assessment_binding import BoundDeadlineExceeded, record_wire_events
from tempera.state.operation import OperationPlan


@dataclass(frozen=True)
class OperationOutcome:
    reason: str
    report: Path


class OperationLifecycle:
    def __init__(self, directory: Path, plan: OperationPlan | None):
        self.plan = plan
        self.ledger = AssessmentLedger(directory)
        self.ledger.start(plan)
        self._lock = Lock()
        self._reason: str | None = None
        self._base: str | None = None

    @staticmethod
    def allocate_run_directory(root: Path, run_id: str) -> Path:
        # Command runs own a fresh namespace. Reopening is only for the publisher.
        directory = root / "runs" / run_id
        local_output_path(directory).mkdir(parents=True, exist_ok=False)
        return directory

    @property
    def stopped(self) -> bool:
        return self._reason is not None

    def verified_artifact_refs(self):
        return {r.ref for r in self.ledger.results() if r.artifact is not None}

    def run_runtime(self, core, *, artifact_store=None):
        """Adapter for a separately constructed policy context."""

        def stop():
            if core._bound_response_failed:
                return "error"
            if core._stop_if_run_deadline_exceeded():
                return "deadline_exceeded"
            return None

        def collect():
            if self.plan is not None:
                record_wire_events(
                    self.ledger, core.evidence_store.effect_records(), core.run_id
                )

        def close():
            try:
                close_http = getattr(core.http_executor, "close", None)
                if callable(close_http):
                    close_http()
            finally:
                core.state._known_secrets = ()

        if core._run_deadline is None:
            core._run_deadline = core._clock() + core.max_run_seconds
        return self._run_work(
            core, artifact_store=artifact_store, poll=stop, collect=collect, close=close,
            normalized_mission=core._mission,
        )

    def _run_work(
        self,
        core,
        *,
        artifact_store,
        poll,
        collect=None,
        close=None,
        local_inputs=False,
        normalized_mission=None,
    ):
        from tempera.assessment.work_engine import WorkEngine

        if self.ledger.terminal_reason() is not None:
            self.republish(self.ledger.directory)
            return core.state

        engine = None
        saved_count = None
        work_stop = None

        def body():
            nonlocal engine, work_stop
            options = {}
            if normalized_mission is not None:
                options["normalized_mission"] = normalized_mission
            if local_inputs:
                # execute() has bound the plan's approved references by this point.
                def checkpoint(phase, work):
                    secrets = getattr(core, '_secrets', ())
                    report_ref = work['report_ref']
                    if redact(report_ref, known_secrets=secrets) != report_ref:
                        work['report_ref'] = None
                        work['report_ref_withheld'] = True
                    for step in work['steps']:
                        result = step['result']
                        refs = result['source_refs']
                        safe = [ref for ref in refs if redact(ref, known_secrets=secrets) == ref]
                        result['source_refs'] = safe
                        if len(safe) != len(refs):
                            result['withheld_ref_count'] = len(refs) - len(safe)
                    self.ledger.record_work_history(phase, work)

                options['checkpoint'] = checkpoint
                verified = tuple(self.ledger.results())
                if verified:
                    options["verified_artifacts"] = verified
                if getattr(core, 'recheck', None) is not None:
                    options['recheck'] = core.recheck
            engine = WorkEngine(
                core.config, plan=self.plan, pre_report=core._pre_report, **options
            )
            result = engine.run(stop=stop)
            # Job outcomes (e.g. insufficient data) are not lifecycle errors.
            work_stop = {
                "deadline_exceeded": "deadline_exceeded",
                "run_deadline_exceeded": "deadline_exceeded",
                "cancelled": "cancelled",
                "stop_error": "error",
            }.get(result.reason)
            if options.get('recheck') and work_stop is None and not any(
                step.task.kind == 'recheck_finding' for step in result.steps
            ):
                raise ValueError('follow-up work did not produce a recheck result')

        def save():
            nonlocal saved_count
            work = (
                engine.to_dict()
                if engine is not None
                else {
                    "reason": "not_started",
                    "steps": [],
                    "jobs": [],
                    "report_ref": None,
                }
            )
            if local_inputs and work.get("vm_review") is not None:
                run_id = self.ledger.directory.name
                for index, step in enumerate(work['steps'], 1):
                    step.update(operation_id=run_id, run_id=run_id, work_id=f'{run_id}:{index}')
                    if step.get('origin'):
                        step['origin_work_id'] = f"{run_id}:{step['origin']}"
                request = getattr(core, 'recheck', None)
                self.ledger._capture_vm_review(work['vm_review'], core._pre_report, work=work,
                                               finding_id=request['finding_id'] if request else None)
            core._save_work_results(work, self._reason)
            saved_count = len(work["steps"])

        def render():
            report = core._save_artifacts()
            if saved_count is not None:
                report += (
                    f"\nOffline review: work-results.json ({saved_count} local steps)\n"
                )
            return report

        def stop():
            return poll() or work_stop

        self.execute(
            body=body,
            stop=stop,
            store=artifact_store,
            render=render,
            save=save,
            collect=collect,
            close=close,
        )
        return core.state

    def execute(
        self,
        *,
        body=None,
        stop=None,
        store: ImportedEvidenceStore | None = None,
        save=None,
        collect=None,
        render=None,
        close=None,
        propagate=True,
    ) -> OperationOutcome:
        """One body attempt, then only finalization. Never retry external effects."""
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("operation already running")
        try:
            previous = self.ledger.terminal_reason()
            if previous is not None:
                self._reason = previous
                return OperationOutcome(previous, self.republish(self.ledger.directory))
            if self.stopped:
                return self._publish()

            primary: BaseException | None = None

            @contextmanager
            def phase():
                nonlocal primary
                try:
                    yield
                except BoundDeadlineExceeded:
                    if self._reason is None:
                        self._reason = "deadline_exceeded"
                except BaseException as exc:  # noqa: BLE001 - propagate after cleanup.
                    # Preserve the body exception through every independent cleanup.
                    if primary is None:
                        primary = exc
                        if self._reason in (None, "completed"):
                            self._reason = (
                                "cancelled"
                                if isinstance(exc, KeyboardInterrupt)
                                else "error"
                            )

            try:
                with phase():
                    self._reason = stop() if stop else None
                    if (
                        self.plan is not None
                        and self.plan.artifact_refs
                        and not self.stopped
                    ):
                        # Python callers may already have bound the exact immutable results.
                        verified = self.verified_artifact_refs()
                        for ref in self.plan.artifact_refs:
                            if store is not None:
                                self.ledger.bind_artifact(store, ref)
                            elif ref not in verified:
                                raise ValueError(
                                    "approved artifacts require an artifact store"
                                )
                            self._reason = stop() if stop else None
                            if self.stopped:
                                break
                    if body is not None and not self.stopped:
                        body()
                        self._reason = stop() if stop else None
                self._reason = self._reason or "completed"
                if save:
                    with phase():
                        save()
                if collect:
                    with phase():
                        collect()
                if render:
                    with phase():
                        self._base = render()
            finally:
                if close:
                    with phase():
                        close()
            if render is not None and self._base is None:
                self._base = (
                    f"Run: {self.ledger.directory.name}\nTermination: {self._reason}\n"
                    "Evidence directory: evidence/\n"
                )
            try:
                outcome = self._publish()
            finally:
                if primary is not None and (
                    propagate or not isinstance(primary, (Exception, KeyboardInterrupt))
                ):
                    raise primary
            return outcome
        finally:
            self._lock.release()

    def _publish(self) -> OperationOutcome:
        assert self._reason is not None
        kwargs = {} if self._base is None else {"base_report": self._base}
        report = self.ledger.finish(self._reason, **kwargs)
        committed = self.ledger.terminal_reason()
        if committed is None:
            raise RuntimeError("published operation lacks a terminal reason")
        return OperationOutcome(committed, report)

    @staticmethod
    def run_config(
        config_path: str | Path | dict,
        *,
        mission: bool | None = None,
        operation_plan=None,
        pre_report=None,
        offline_roe_decision=None,
        artifact_store=None,
        normalized_mission=None,
        recheck=None,
    ):
        """Run a general or mission config without constructing an execution adapter."""
        from tempera.assessment.local_run import LocalRun

        if pre_report is not None and operation_plan is None:
            raise ValueError("pre_report requires a bound operation")
        if artifact_store is not None and operation_plan is None:
            raise ValueError("artifact store requires a bound operation")
        runtime = LocalRun(
            str(config_path) if isinstance(config_path, Path) else config_path,
            mission=mission,
            operation_plan=operation_plan,
            pre_report=pre_report,
            offline_roe_decision=offline_roe_decision,
            normalized_mission=normalized_mission,
            recheck=recheck,
        )
        state = runtime.run(artifact_store=artifact_store)
        return runtime, state

    @staticmethod
    def republish(directory: Path | str) -> Path:
        """Publish only bytes already committed in an existing run directory."""
        return AssessmentLedger.republish(directory)
