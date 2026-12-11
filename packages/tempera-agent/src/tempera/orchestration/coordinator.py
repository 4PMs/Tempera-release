"""Task-owned Planner/Worker cycle based on ARTEX engine and exploration state.

This module coordinates graph writes. Concrete model and tool adapters are supplied
by the caller; no old Tempera planner, executor, or PolicyGate runtime is imported.

Source: artex_kor@556495c52ce724f02858b02d0efd61af93dcac1b,
server/engine.go and server/engine_timeout.go (GNU AGPL v3).
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, wait
from dataclasses import dataclass, replace
from inspect import signature
from math import isfinite
from threading import Thread
from time import monotonic, time

from tempera.db.assets import AssetStore
from tempera.db.tasks import TaskStore
from tempera.knowledge.graph import build_run_graph, chains_enabled_by_access, plan_attack_chains
from tempera.orchestration.control import AbortCause, RunControlChannel
from tempera.orchestration.progress import DEFAULT_STALL_ROUNDS, ProgressTracker
from tempera.intents.scheduling import MAX_SEMANTIC_FAILURES
from tempera.verification.claims import ClaimSpec


@dataclass(frozen=True)
class IntentRequest:
    summary: str
    priority: int = 0
    parent_id: int | None = None
    intent_id: str | None = None
    depends_on: tuple[str | int, ...] = ()
    asset_scope: tuple[str, ...] = ()
    methodology_id: str | None = None
    methodology_version: str | None = None
    completion_conditions: tuple[str, ...] = ()
    required_evidence: tuple[str, ...] = ()
    roe_snapshot: dict | None = None
    resource_constraints: tuple[str, ...] = ()
    plan_version: str = "1"
    # The customer objective this intent serves, and the coverage items it claims to cover once verified.
    objective_id: str | None = None
    covers: tuple[str, ...] = ()
    attack_phase: str = "analysis"


@dataclass(frozen=True)
class FindingRequest:
    """A Planner proposal that must be grounded before it is persisted."""

    source_intent_id: int
    fact_ids: tuple[int, ...]
    name: str
    severity: str
    summary: str
    # MITRE CWE the Planner judged this evidence to show; the console validates it against its reference.
    cwe_id: str | None = None
    # CVSS v3.1 base vector the Planner rated the evidence with, and why; None when it gave none or a malformed one.
    cvss_vector: str | None = None
    cvss_rationale: str | None = None
    # Optional structured claim. The system selects the VerificationRule.
    claim_spec: ClaimSpec | None = None


@dataclass(frozen=True)
class PlanResult:
    intents: tuple[IntentRequest, ...] = ()
    # Existing fact/finding ID proves an open goal; direct source tasks are allowed.
    proofs: tuple[tuple[int, int], ...] = ()
    findings: tuple[FindingRequest, ...] = ()

    def __post_init__(self) -> None:
        for name, value in (("intents", self.intents), ("proofs", self.proofs), ("findings", self.findings)):
            if not isinstance(value, tuple):
                raise TypeError(f"PlanResult.{name} must be a tuple")
        for proof in self.proofs:
            if (not isinstance(proof, tuple) or len(proof) != 2
                    or any(type(item) is not int or item < 1 for item in proof)):
                raise ValueError("PlanResult.proofs must contain positive fact/goal id pairs")


@dataclass(frozen=True)
class WorkerResult:
    state: str = 'done'
    facts: tuple[str, ...] = ()
    findings: tuple[str, ...] = ()
    # Indexes refer to facts followed by findings created by this result.
    proofs: tuple[tuple[int, int], ...] = ()
    completion_reason: str | None = None

    def __post_init__(self) -> None:
        if self.state not in {"done", "blocked", "stopped"}:
            raise ValueError("WorkerResult.state must be done, blocked, or stopped")
        for name, value in (("facts", self.facts), ("findings", self.findings), ("proofs", self.proofs)):
            if not isinstance(value, tuple):
                raise TypeError(f"WorkerResult.{name} must be a tuple")
        if any(not isinstance(item, str) or not item.strip() for item in (*self.facts, *self.findings)):
            raise ValueError("WorkerResult facts and findings must be nonempty strings")
        for proof in self.proofs:
            if (not isinstance(proof, tuple) or len(proof) != 2
                    or any(type(item) is not int or item < 0 for item in proof)):
                raise ValueError("WorkerResult.proofs must contain nonnegative fact/finding index pairs")


@dataclass(frozen=True)
class WorkerContext:
    """Cooperative cancellation boundary for one claimed intent."""

    task_id: int
    intent_id: int
    owner: str
    pause_generation: int
    _active: Callable[[], bool]
    _control: RunControlChannel | None = None

    def is_cancelled(self) -> bool:
        """Return true after an operator or task transition retires this work."""
        if self._control is not None and self._control.is_cancelled():
            return True
        return not self._active()

    def has_steer(self) -> bool:
        """Return true when an operator steer is waiting in memory (PreToolUse check)."""
        return self._control is not None and self._control.has_steer()

    def abort_cause(self) -> AbortCause | None:
        return self._control.abort_cause() if self._control is not None else None


Planner = Callable[[dict], PlanResult]
Worker = Callable[..., WorkerResult]
_logger = logging.getLogger(__name__)
TIMEOUT_SETTLEMENT_GRACE_SECONDS = 90
# Re-plans offered after an empty plan while goals are open and nothing runs, before the Run ends as no_executable_intent.
MAX_EMPTY_PLAN_NUDGES = 2
CAPABILITY_ONLY_EMPTY_PLAN_NUDGES = 8
EXHAUSTIVE_EMPTY_PLAN_NUDGES = 8


def _start_call(call, *args) -> Future:
    """A stalled call must not keep the CLI process alive after settlement."""
    future = Future()

    def invoke():
        if not future.set_running_or_notify_cancel():
            return
        try:
            result = call(*args)
        except BaseException as exc:  # noqa: BLE001 - a Future must finish even if its call exits.
            future.set_exception(exc)
        else:
            future.set_result(result)

    Thread(target=invoke, daemon=True).start()
    return future


class TaskCoordinator:
    """Advance one task, returning when it is done, paused, waiting or step-limited."""

    def __init__(self, store: TaskStore, planner: Planner, worker: Worker,
                 *, clock: Callable[[], float] = time,
                 planner_coalesce_seconds: float = 0.0,
                 planner_heartbeat_seconds: float = 0.0,
                 finding_recorder=None, finding_verifier=None,
                 verification_observer=None, intent_completion_verifier=None,
                 followup_admitter=None, eligibility=None, budget_gate=None,
                 schedule_weights=None, stall_rounds=DEFAULT_STALL_ROUNDS,
                 semantic_failure_limit=MAX_SEMANTIC_FAILURES,
                 closing_round=False, closing_round_seconds=120.0, goal_claim_verifier=None,
                 capability_only=False, control: RunControlChannel | None = None,
                 exhaustive_assessment=False):
        if (type(planner_coalesce_seconds) not in (int, float)
                or not isfinite(planner_coalesce_seconds)
                or not 0 <= planner_coalesce_seconds <= 1):
            raise ValueError('planner_coalesce_seconds must be between 0 and 1')
        if (type(planner_heartbeat_seconds) not in (int, float)
                or not isfinite(planner_heartbeat_seconds)
                or planner_heartbeat_seconds < 0):
            raise ValueError('Planner heartbeat 간격은 0 이상 유한한 숫자여야 합니다')
        self.store = store
        self.planner = planner
        self.worker = worker
        self.execution_metrics = {}
        try:
            signature(worker).bind({}, {}, None)
        except (TypeError, ValueError):
            self.worker_accepts_context = False
        else:
            self.worker_accepts_context = True
        self.clock = clock
        self.planner_coalesce_seconds = float(planner_coalesce_seconds)
        self.planner_heartbeat_seconds = float(planner_heartbeat_seconds)
        self.control = control
        self.finding_recorder = finding_recorder
        self.finding_verifier = finding_verifier
        self.verification_observer = verification_observer
        self.intent_completion_verifier = intent_completion_verifier
        # followup_admitter(state, intent, report) -> IntentRequests a refusal asked for; the store admits them.
        self.followup_admitter = followup_admitter
        # eligibility(intent) -> reason | None: ROE check applied before scoring; a reason blocks the intent.
        self.eligibility = eligibility
        # budget_gate() -> True when no more model-backed work may start.
        self.budget_gate = budget_gate
        self.schedule_weights = schedule_weights
        self.capability_only = capability_only
        self.exhaustive_assessment = bool(exhaustive_assessment)
        self.max_empty_plan_nudges = (CAPABILITY_ONLY_EMPTY_PLAN_NUDGES
                                      if capability_only else
                                      (EXHAUSTIVE_EMPTY_PLAN_NUDGES if self.exhaustive_assessment
                                       else MAX_EMPTY_PLAN_NUDGES))
        self.progress = ProgressTracker(stall_rounds, capability_only=capability_only,
                                        semantic_failure_limit=semantic_failure_limit)
        # When every objective is met, give the Strategy Agent one last look at what the Workers found, so findings
        # they support are recorded before the run closes. No new intents are accepted in that round.
        self.closing_round = closing_round
        self.closing_round_seconds = closing_round_seconds
        self.closing_log: list[dict] = []
        self.followup_log: list[dict] = []
        self.empty_plan_log: list[dict] = []
        self.finding_rejections: list[dict] = []
        # goal_claim_verifier(state, goal_id, evidence_id) -> report dict; only verdict "verified" marks a goal met.
        # Without one, a claim is applied as before (unit tests of the orchestration alone).
        self.goal_claim_verifier = goal_claim_verifier
        self.goal_claims: list[dict] = []

    def _verified_proofs(self, task_id: int, proofs, *, final: bool = False) -> tuple:
        """A `prove_goal` is a claim. Each one is judged on its own; only the verified ones reach the store, and the
        judgement (accepted or not) is kept on the goal so Strategy sees why and the report shows it."""
        if not proofs or self.goal_claim_verifier is None:
            return tuple(proofs)
        state = self.store.show(task_id)
        accepted = []
        for goal_id, evidence_id in proofs:
            try:
                report = self.goal_claim_verifier(state, goal_id, evidence_id)
            except Exception as exc:  # noqa: BLE001 - a failed judgement fails closed
                report = {'verdict': 'unverified', 'reason': f'goal_verifier_error:{type(exc).__name__}'}
            entry = {'goal_id': goal_id, 'evidence_id': evidence_id, 'final': final, **report}
            self.goal_claims.append(entry)
            try:
                self.store.save_verification_feedback(task_id, goal_id, {
                    'goal_id': goal_id, 'claim_evidence_id': evidence_id, 'verdict': report.get('verdict'),
                    'reason': report.get('reason'), 'missing': report.get('missing') or list(report.get('unmet') or ())})
            except ValueError:
                pass
            if report.get('verdict') == 'verified':
                accepted.append((goal_id, evidence_id))
        return tuple(accepted)

    def _prepare_findings(self, task_id: int, findings) -> tuple:
        """Ground each proposed finding on its own. One that fails grounding is not recorded (and is logged); it no longer
        takes the rest of the plan, or the Run, down with it."""
        prepared = []
        for finding in findings:
            try:
                prepared.extend(self.finding_recorder.prepare(task_id, (finding,)))
            except ValueError as exc:
                self.finding_rejections.append({'source_intent_id': getattr(finding, 'source_intent_id', None),
                                                'name': getattr(finding, 'name', None), 'reason': str(exc)[:200]})
        return tuple(prepared)

    def _record_scope_refusals(self, task_id: int) -> None:
        """Keep what the Planner proposed outside the operator-approved scope (refused, never run) on the task, so the goal it
        would have served is reported as limited by that scope and the model keeps seeing the refusal."""
        for item in list(getattr(self.planner, 'scope_refusals', None) or ()):
            try:
                self.store.record_scope_refusal(task_id, item['summary'], asset_scope=(item['url'],))
            except (KeyError, ValueError):
                continue
        for item in list(getattr(self.planner, 'capability_refusals', None) or ()):
            try:
                self.store.record_capability_refusal(task_id, item['summary'], asset_scope=((item['url'],) if item.get('url') else ()))
            except (KeyError, ValueError):
                continue

    @staticmethod
    def _scope_refused(state: dict) -> bool:
        return any(i['state'] == 'blocked' and i.get('status_reason') in (TaskStore.SCOPE_REFUSAL_REASON,
                                                                         TaskStore.CAPABILITY_REFUSAL_REASON)
                   for i in state['intents'])

    @staticmethod
    def _empty_plan_context(state: dict, nudge: int, max_empty_plans: int) -> dict:
        """What Strategy is told after it proposed nothing while goals are still open."""
        return {
            'empty_plan': nudge, 'max_empty_plans': max_empty_plans,
            'open_goals': [{'id': g['id'], 'text': g['text']} for g in state['goals'] if g['state'] == 'open'],
            'instruction': ('The last plan queued no new work, but the goals above are still open and no work is running. '
                            'If a confirmed fact already establishes a goal, call prove_goal citing it. Otherwise propose '
                            'a different in-scope action toward the goal (repeats of completed reads are dropped). '
                            'Propose nothing only if no further in-scope action could help; the run then ends unmet.'),
        }

    def _settle_timeout(self, task_id: int, settle_by: float) -> str:
        self.store.expire_running(task_id)
        state = self.store.show(task_id)
        if state['status'] in ('done', 'failed', 'timeout'):
            return state['status']
        if not state['open_goal_ids']:
            self.store.set_terminal(task_id, 'done')
            return self.store.show(task_id)['status']
        met = False
        if self.clock() < settle_by:
            final_call = _start_call(self.planner, {**state, 'final': True})
            try:
                plan = final_call.result(timeout=max(0, settle_by - self.clock()))
                if isinstance(plan, PlanResult) and self.clock() < settle_by:
                    met = self.store.apply_final_plan(
                        task_id, proofs=self._verified_proofs(task_id, plan.proofs, final=True))
            except Exception:  # noqa: BLE001 - failed final judgment must settle the task.
                final_call.cancel()
        status = 'done' if met else 'timeout'
        self.store.set_terminal(task_id, status)
        return self.store.show(task_id)['status']

    def _handle_refusal(self, task_id, state, intent, report) -> None:
        """A refused completion feeds back: the Strategy Agent sees why, and any extra verification the
        Verification Agent asked for goes through admission (never straight to the target)."""
        self.store.save_verification_feedback(
            task_id, intent['id'], {'intent_id': intent.get('intent_id', intent['id']), **report.feedback()})
        entry = {'intent_id': intent.get('intent_id', intent['id']), 'requested': [r.to_dict() for r in report.request_more],
                 'admitted': [], 'rejected': None}
        if self.followup_admitter is not None and any(r.kind != 'replan' for r in report.request_more):
            try:
                requests = tuple(self.followup_admitter(state, intent, report))
                if requests:
                    entry['admitted'] = self.store.add_verification_followups(task_id, intent['id'], requests)
                else:
                    entry['rejected'] = 'not_admissible'
            except ValueError as exc:
                entry['rejected'] = str(exc)
        self.followup_log.append(entry)

    def _closing_round(self, task_id) -> None:
        """One bounded Strategy round after the objectives are met. Findings are admitted exactly as in a normal round
        (prepared, shadow-verified, grounded in stored traffic); intents it proposes are dropped."""
        state = self._planning_state(task_id)
        revision = state['worker_revision']
        entry = {'worker_revision': revision, 'findings': 0, 'error': None}
        call = _start_call(self.planner, {**state, 'closing': True})
        try:
            plan = call.result(timeout=self.closing_round_seconds)
            if not isinstance(plan, PlanResult):
                raise TypeError('planner must return PlanResult')
            prepared = ()
            if plan.findings:
                if self.finding_recorder is None:
                    raise ValueError('Planner findings require a finding recorder')
                prepared = self._prepare_findings(task_id, plan.findings)
            if self.finding_verifier is not None:
                for finding in prepared:
                    try:
                        verdict = self.finding_verifier.verify(finding)
                    except Exception:  # noqa: BLE001 - shadow verification never changes execution
                        verdict = None
                    if self.verification_observer is not None:
                        self.verification_observer(finding, verdict)
            self.store.apply_plan(task_id, intents=(), proofs=(), findings=prepared,
                                  observed_worker_revision=revision)
            entry['findings'] = len(prepared)
        except Exception as exc:  # noqa: BLE001 - a failed closing round must not stop the run from closing
            call.cancel()
            entry['error'] = f"{type(exc).__name__}:{getattr(exc, 'code', '')}"
        self.closing_log.append(entry)

    def _planning_state(self, task_id, stall=None) -> dict:
        state = self.store.show(task_id)     # verification_feedback comes from the store, so it survives a restart
        if stall is not None:
            state['stall'] = stall
        state['asset_relations'] = self._live_asset_relations(task_id)
        state['suggested_next_steps'] = self._live_attack_chain_suggestions(task_id, state)
        return state

    def _live_asset_relations(self, task_id) -> list[dict]:
        try:
            return AssetStore(self.store).task_asset_edges(task_id)
        except (ValueError, TypeError, KeyError):
            return []  # Advisory enrichment only: a lookup failure must never block planning.

    def _live_attack_chain_suggestions(self, task_id, state: dict) -> list[dict]:
        """Rank in-progress attack paths from evidence already recorded this run -- including any
        captured-access relation (AssetStore.link_relation) -- so the Planner can see a path a
        prior turn's evidence already opened instead of only learning it from the final report.
        Read-only and advisory: it is handed to the Planner as a hint, never consulted by
        ActionBoundary, and it cannot create, approve or widen anything by itself."""
        try:
            asset_store = AssetStore(self.store)
            assets = asset_store.task_assets(task_id)
            relations = state.get('asset_relations') or asset_store.task_asset_edges(task_id)
            attack_chain = [{
                'node_id': intent['id'],
                'state': intent['state'],
                'phase': intent.get('attack_phase') or 'analysis',
                'preconditions': {
                    'depends_on': list(intent.get('depends_on') or ()),
                    'asset_scope': list(intent.get('asset_scope') or ()),
                },
                'result': {'evidence_refs': [
                    edge['target'] for edge in state.get('edges', ())
                    if edge['source'] == intent['id'] and edge['relation'] == 'yields'
                ]},
            } for intent in state.get('intents', ())]
            graph = build_run_graph(assets=assets, attack_chain=attack_chain, asset_relations=relations)
            ranked = plan_attack_chains(graph, objectives=state.get('objectives', ()), limit=5)
            return chains_enabled_by_access(graph, ranked)
        except (ValueError, TypeError, KeyError):
            return []  # Advisory enrichment only: a lookup failure must never block planning.

    def run(self, task_id: int, *, owner: str = 'worker-1', max_steps: int | None = None,
            worker_count: int = 1, resident: bool = False,
            adaptive_steps: bool = False, max_steps_ceiling: int = 1000,
            unbounded_steps: bool = False, max_planner_calls: int | None = None) -> str:
        if max_steps is not None and (type(max_steps) is not int or max_steps < 1):
            raise ValueError('max_steps must be positive or None')
        if not isinstance(owner, str) or not owner.strip():
            raise ValueError('worker owner must be nonempty')
        if type(worker_count) is not int or worker_count < 1:
            raise ValueError('worker_count must be positive')
        if type(resident) is not bool:
            raise ValueError('상주 Planner 설정은 참/거짓이어야 합니다')
        if resident and self.planner_heartbeat_seconds <= 0:
            raise ValueError('상주 Planner에는 양수 heartbeat 간격이 필요합니다')
        if type(adaptive_steps) is not bool:
            raise ValueError('adaptive_steps must be a boolean')
        if type(unbounded_steps) is not bool:
            raise ValueError('unbounded_steps must be a boolean')
        if type(max_steps_ceiling) is not int or max_steps_ceiling < 1:
            raise ValueError('max_steps_ceiling must be a positive integer')
        if max_steps is not None and max_steps_ceiling < max_steps:
            raise ValueError('max_steps_ceiling must be an integer >= max_steps')
        if max_planner_calls is not None and (
                type(max_planner_calls) is not int or max_planner_calls < 1):
            raise ValueError('max_planner_calls must be a positive integer or None')
        if max_steps is None:
            unbounded_steps = True
            max_steps = max_steps_ceiling
        # Planner calls are bounded independently from Worker actions.  This keeps
        # the action budget meaningful while retaining a hard safety ceiling for
        # repeated planning or finalization rounds.
        if max_planner_calls is None:
            # `max_steps + 1` (one bounded finalization turn) assumed one Planner call per
            # Worker action. In practice a single action routinely costs the Planner two calls --
            # one to issue the http_request/scoped_http_get intent, a second to issue the
            # diagnostic_read_artifact that actually reads what it returned, since the Worker's
            # own completion message carries only a summary (status, sha256, extracted field
            # names), not the filtered body -- plus occasional re-plan turns that commit no new
            # intent at all. At that true ratio the Planner-call budget was exhausted at ~75% of
            # the configured action budget on observed runs (e.g. 46/46 Planner calls against only
            # 34/45 Worker actions), ending the run on `step_limit` with real action budget still
            # unspent -- a tighter ceiling than max_steps was ever meant to express, not a
            # deliberate ratio. Double the allowance (plus the one finalization turn) so the
            # configured action budget, not this derived one, is what actually constrains a run.
            max_planner_calls = (
                max_steps_ceiling if unbounded_steps
                else min(max_steps * 2 + 1, max_steps_ceiling + 1)
            )
        planner_call_ceiling = max_steps_ceiling if unbounded_steps else max_steps_ceiling + 1
        if max_planner_calls > planner_call_ceiling:
            raise ValueError(f'max_planner_calls must be <= {planner_call_ceiling}')
        return self._run_pool(task_id, owner, max_steps, worker_count, resident,
                              adaptive_steps, max_steps_ceiling, unbounded_steps,
                              max_planner_calls)

    def _run_pool(self, task_id: int, owner: str, max_steps: int,
                  worker_count: int, resident: bool, adaptive_steps: bool,
                  max_steps_ceiling: int, unbounded_steps: bool,
                  max_planner_calls: int) -> str:
        """Run one Planner and distinct claimed intents in separate bounded slots.

        The coordinator alone commits Planner and Worker results. A slow Planner
        does not prevent an idle Worker slot from claiming an existing intent.
        Already started calls cannot be interrupted; terminal state discards late
        results, while pause permits started Worker observations to settle.
        """
        action_steps = 0
        planner_calls = 0
        effective_max_steps = max_steps
        pending = {}  # future -> (intent id, slot owner, pause generation)
        planning = None  # (future, worker revision, pause generation seen by the Planner)
        deadline = None
        failed_planner_state = None  # (worker revision, pause generation)
        slot_owners = ([owner] if worker_count == 1 else
                       [f'{owner}#{index}' for index in range(1, worker_count + 1)])
        coalesce_revision = -1
        coalesce_until = 0.0
        last_planner_at = self.clock()
        finalization_planner_called = False
        progress_revision = -1
        force_replan = None      # stall context for one limited re-plan
        planning_steer = []      # operator instruction ids the Planner call in flight is working on
        stalled = False
        closing_done = False
        empty_plans = 0          # consecutive empty plans while goals were open and nothing was running

        def finish(reason: str, *, limit_kind: str | None = None) -> str:
            self.execution_metrics = {
                "action_steps": action_steps,
                "planner_calls": planner_calls,
                "total_steps": action_steps + planner_calls,
                "action_step_limit": None if unbounded_steps else effective_max_steps,
                "planner_call_limit": max_planner_calls,
                "termination_reason": reason,
            }
            if limit_kind is not None:
                self.execution_metrics["limit_kind"] = limit_kind
            return reason

        def in_flight():
            return (*pending, *((planning[0],) if planning is not None else ()))

        def invoke_worker(state, intent, context):
            if self.worker_accepts_context:
                return self.worker(state, intent, context)
            return self.worker(state, intent)

        def settle(future):
            intent_id, slot_owner, pause_generation = pending.pop(future)
            current = self.store.show(task_id)
            if not any(intent['id'] == intent_id and intent['state'] == 'running'
                       and intent['owner'] == slot_owner for intent in current['intents']):
                # An operator or Planner stopped this exact work while it ran.
                # The callable may finish later, but its result is not accepted.
                return
            try:
                result = future.result()
                if not isinstance(result, WorkerResult):
                    raise TypeError('worker must return WorkerResult')
                result_state = result.state
                completion_reason = result.completion_reason
                report = None
                refused = False
                if result_state == 'done' and self.intent_completion_verifier is not None:
                    # The intent this future was started for, not whatever the scheduling loop last claimed.
                    settled_intent = next(item for item in current['intents'] if item['id'] == intent_id)
                    try:
                        verified = self.intent_completion_verifier(current, settled_intent, result)
                    except Exception:  # noqa: BLE001 - completion verification fails closed.
                        verified = False
                        completion_reason = 'completion_verifier_error'
                    # A verifier may return a bool or a judgement object with .complete and .reason.
                    judged_complete = getattr(verified, 'complete', verified)
                    if hasattr(verified, 'request_more'):
                        report = verified
                    if not judged_complete:
                        refused = True
                        result_state = 'blocked'
                        completion_reason = (completion_reason or getattr(verified, 'reason', None)
                                             or 'completion_unverified')
                judged = (getattr(report, 'judgement', None) or {}).get('extras') or {}
                # A refused completion withholds credit (the intent stays blocked: no coverage, its successors are held),
                # never the observation itself. The request really ran and its response is stored, so the fact stays
                # citable by Strategy (findings, goal proofs). Dropping it would lose it for good: an identical action is
                # never sent again.
                observed = result.state == 'done'
                persisted_facts = result.facts if observed else ()
                persisted_findings = result.findings if observed else ()
                persisted_proofs = result.proofs if result_state == 'done' else ()
                self.store.apply_worker_result(
                    task_id, intent_id, slot_owner, state=result_state,
                    facts=persisted_facts, findings=persisted_findings, proofs=persisted_proofs,
                    expected_pause_generation=pause_generation,
                    reason=completion_reason,
                    evidence_refs=(tuple(getattr(report, 'evidence_refs', ()))
                                   if result_state == 'done' else ()),
                    # Without a judgement there is nothing to doubt; with one, coverage needs a live look at the target.
                    live_observation=judged.get('live_http_observations', 1) > 0,
                    attempt_outcomes=tuple(judged.get('outcomes') or ()),
                    coverage_unjudged=(report is not None and getattr(report, 'coverage', None) is None),
                    covers_credited=(None if getattr(report, 'coverage', None) is None else
                                     {item for item, entry in report.coverage.items()
                                      if entry.get('verdict') == 'satisfied'}),
                )
                if report is not None and refused:
                    self._handle_refusal(task_id, current, settled_intent, report)
            except Exception:  # noqa: BLE001 - isolate a failed Worker.
                current = self.store.show(task_id)
                if (current['status'] in ('done', 'failed', 'timeout')
                        or not any(intent['id'] == intent_id and intent['state'] == 'running'
                                   and intent['owner'] == slot_owner
                                   for intent in current['intents'])):
                    return
                self.store.apply_worker_result(task_id, intent_id, slot_owner,
                                               state='blocked',
                                               expected_pause_generation=pause_generation,
                                               reason='worker_failed')

        try:
            while True:
                for future in tuple(pending):
                    if future.done():
                        settle(future)

                if planning is not None and planning[0].done():
                    future, observed_revision, observed_generation = planning
                    planning = None
                    steer_ids, planning_steer = planning_steer, []
                    current = self.store.show(task_id)
                    current_context = (
                        current['pause_generation'] == observed_generation
                        and current['status'] not in ('paused', 'done', 'failed', 'timeout')
                        and not current['settling']
                        and (current['deadline_at'] is None
                             or self.clock() < current['deadline_at'])
                    )
                    if steer_ids and not current_context:
                        self.store.requeue_instructions(steer_ids)   # paused or stopped meanwhile: it waits, it is not lost
                        steer_ids = []
                    try:
                        plan = future.result()
                    except ValueError as exc:
                        # Invalid proposals, including out-of-scope actions, are
                        # task failures only while their execution context is
                        # current. A paused run cannot fail after it is resumed.
                        if steer_ids:
                            # What the operator asked for led to a plan the policy refuses: that is a rejected instruction,
                            # not a failed task.
                            self.store.finish_instructions(steer_ids, 'rejected', str(exc)[:300])
                        elif current_context:
                            raise
                    except Exception as exc:  # noqa: BLE001 - keep Workers alive after a Planner error.
                        if type(exc).__name__ == 'PlannerProviderCancelledError' or (
                                self.control is not None and self.control.is_cancelled()):
                            if steer_ids:
                                self.store.requeue_instructions(steer_ids)
                            continue
                        if steer_ids:
                            self.store.finish_instructions(steer_ids, 'failed', f'planner_error:{type(exc).__name__}')
                        if current_context:
                            failed_planner_state = (observed_revision, observed_generation)
                            _logger.warning('Planner call failed for task %s (%s); awaiting a new observation',
                                            task_id, type(exc).__name__)
                    else:
                        committed_plan = False
                        if not isinstance(plan, PlanResult):
                            if current_context:
                                raise TypeError('planner must return PlanResult')
                        elif current_context:
                            try:
                                prepared_findings = ()
                                if plan.findings:
                                    if self.finding_recorder is None:
                                        raise ValueError('Planner findings require a finding recorder')
                                    prepared_findings = self._prepare_findings(task_id, plan.findings)
                                if self.finding_verifier is not None:
                                    for finding in prepared_findings:
                                        try:
                                            verdict = self.finding_verifier.verify(finding)
                                        except Exception as exc:  # noqa: BLE001 - Shadow must not change legacy execution.
                                            _logger.warning(
                                                'Shadow verification failed for task %s: %s',
                                                task_id, type(exc).__name__,
                                            )
                                            verdict = None
                                        if self.verification_observer is not None:
                                            self.verification_observer(finding, verdict)
                                # Only judged-verified goal claims are applied; the plan is what was actually accepted,
                                # so a plan of refused claims alone counts as empty and Strategy is asked again.
                                plan = replace(plan, proofs=self._verified_proofs(task_id, plan.proofs))
                                self.store.apply_plan(
                                    task_id,
                                    intents=plan.intents,
                                    proofs=plan.proofs,
                                    findings=prepared_findings,
                                    observed_worker_revision=observed_revision,
                                    expected_pause_generation=observed_generation,
                                )
                                committed_plan = True
                                if steer_ids:
                                    refused = list(getattr(self.planner, 'refusals', None) or ())
                                    if refused and not plan.intents and not plan.proofs and not plan.findings:
                                        # Everything Strategy proposed for it was refused by the validator (out of scope,
                                        # malformed): nothing of the instruction was planned.
                                        self.store.finish_instructions(steer_ids, 'rejected', 'plan_refused: ' + refused[0])
                                    else:
                                        self.store.finish_instructions(
                                            steer_ids, 'applied', ('partly_refused: ' + refused[0]) if refused else None,
                                            [request.intent_id or request.summary[:80] for request in plan.intents])
                            except ValueError as exc:
                                if steer_ids:
                                    self.store.finish_instructions(steer_ids, 'rejected', str(exc)[:300])
                                    continue
                                latest = self.store.show(task_id)
                                if (latest['pause_generation'] == observed_generation
                                        and latest['status'] not in (
                                            'paused', 'done', 'failed', 'timeout')
                                        and not latest['settling']
                                        and (latest['deadline_at'] is None
                                             or self.clock() < latest['deadline_at'])):
                                    raise
                        if committed_plan:
                            self._record_scope_refusals(task_id)
                        if committed_plan and plan.intents:
                            empty_plans = 0
                        # A plan that queues no new work (empty, or only findings/claims) leaves nothing to run and no
                        # new result to re-plan on: without a nudge the Run would end here, even right after recording a
                        # finding or having a goal claim refused.
                        if committed_plan and not plan.intents and not pending:
                            current = self.store.show(task_id)
                            if (current['worker_revision'] <= current['planner_revision']
                                    and not any(i['state'] in ('open', 'running')
                                                for i in current['intents'])):
                                if (current['open_goal_ids']
                                        and empty_plans < (1 if self._scope_refused(current)
                                                           else self.max_empty_plan_nudges)):
                                    # One empty reply (a model hesitating, or every proposal dropped as a repeat or
                                    # refused) must not end a Run whose goals are still open. Say so and ask again,
                                    # a bounded number of times; the next empty reply after that ends it as before.
                                    empty_plans += 1
                                    force_replan = self._empty_plan_context(current, empty_plans,
                                                                            self.max_empty_plan_nudges)
                                    self.empty_plan_log.append({'worker_revision': current['worker_revision'],
                                                                'nudge': empty_plans,
                                                                'plan': {'findings': len(plan.findings),
                                                                         'proofs': len(plan.proofs)}})
                                    continue
                                if not current['open_goal_ids'] or plan.findings or plan.proofs:
                                    pass         # the main loop settles a met goal, or ends the Run as before
                                else:
                                    return finish(
                                        'coverage_incomplete' if self.exhaustive_assessment
                                        else ('no_executable_intent' if unbounded_steps else 'waiting'))

                state = self.store.show(task_id)
                deadline = state['deadline_at']
                if state['status'] in ('done', 'failed', 'timeout'):
                    return finish(state['status'])
                now = self.clock()
                if deadline is not None and (state['settling'] or now >= deadline):
                    if not state['settling'] and not self.store.begin_timeout_settlement(task_id, now=now):
                        return self.store.show(task_id)['status']
                    settle_by = deadline + TIMEOUT_SETTLEMENT_GRACE_SECONDS
                    remaining = settle_by - self.clock()
                    calls = in_flight()
                    if calls and remaining > 0:
                        wait(calls, timeout=min(0.1, remaining), return_when=FIRST_COMPLETED)
                        continue
                    return finish(self._settle_timeout(task_id, settle_by))
                if state['status'] == 'paused' or (self.control is not None and self.control.is_cancelled()):
                    if pending or planning is not None:
                        wait((*pending, *((planning[0],) if planning else ())),
                             timeout=0.1, return_when=FIRST_COMPLETED)
                        continue
                    if planning_steer:
                        self.store.requeue_instructions(planning_steer)
                        planning_steer = []
                    if self.control is not None and self.control.is_cancelled():
                        cause = self.control.abort_cause()
                        if cause == AbortCause.PAUSED_BY_USER:
                            self.store.pause(task_id)
                            return finish('paused')
                        return finish('stopped')
                    if self.store.show(task_id)['status'] != 'paused':
                        continue
                    return finish('paused')
                if not state['bootstrapped'] or state['queued']:
                    return finish('waiting')
                if state['worker_revision'] != progress_revision:
                    progress_revision = state['worker_revision']
                    verdict = self.progress.observe(state)
                    if verdict == 'replan':
                        force_replan = self.progress.context(state)
                    elif verdict == 'stalled':
                        stalled = True
                if stalled and not pending and planning is None:
                    return finish('stalled')

                if not state['open_goal_ids']:
                    if any(goal['state'] == 'met' for goal in state['goals']):
                        if (self.closing_round and not closing_done
                                and state['worker_revision'] > state['planner_revision']):
                            if pending or planning is not None:
                                wait((*pending, *((planning[0],) if planning else ())),
                                     timeout=0.1, return_when=FIRST_COMPLETED)
                                continue
                            closing_done = True
                            self._closing_round(task_id)
                            continue
                        self.store.set_terminal(task_id, 'done')
                        return finish('done')
                    if self.store.settle_goalless(task_id):
                        return finish('done')

                if not unbounded_steps and action_steps >= effective_max_steps:
                    if (adaptive_steps and effective_max_steps < max_steps_ceiling
                            and state['open_goal_ids']):
                        # Autonomous runs may buy another bounded tranche when
                        # useful work remains; the ceiling prevents an infinite loop.
                        effective_max_steps = min(
                            max_steps_ceiling,
                            max(effective_max_steps + 100, effective_max_steps * 2),
                        )
                        continue
                    if pending or planning is not None:
                        wait((*pending, *((planning[0],) if planning else ())),
                             timeout=0.1, return_when=FIRST_COMPLETED)
                        continue
                    # A completed Worker may have produced the evidence that
                    # requires one final Planner decision.  Do not spend another
                    # Worker action, but allow that already-earned decision turn
                    # within the independent Planner-call budget.
                    finalization_ready = (
                        state['open_goal_ids']
                        and state['worker_revision'] > state['planner_revision']
                        and planner_calls < max_planner_calls
                    )
                    if not finalization_ready:
                        return finish('step_limit', limit_kind='actions')
                if unbounded_steps and action_steps >= max_steps_ceiling:
                    if pending or planning is not None:
                        wait((*pending, *((planning[0],) if planning else ())),
                             timeout=0.1, return_when=FIRST_COMPLETED)
                        continue
                    return finish('safety_step_limit', limit_kind='actions')

                active = any(i['state'] in ('open', 'running')
                             and not str(i.get('status_reason') or '').startswith('dependency_')
                             for i in state['intents'])
                unplanned = state['worker_revision'] > state['planner_revision']
                if active or pending:
                    finalization_planner_called = False
                elif (unbounded_steps and state['open_goal_ids'] and unplanned
                      and planning is None):
                    if finalization_planner_called:
                        return finish('coverage_incomplete' if self.exhaustive_assessment
                                      else 'no_executable_intent')
                    finalization_planner_called = True
                # While actions wait for an approval the heartbeat has nothing to add: each beat re-plans (and pays for) the same
                # state. New results, a decision or a stall still wake the Planner.
                waiting_for_approval = pending and self.store.approvals_waiting(task_id) > 0
                heartbeat_due = (
                    self.planner_heartbeat_seconds > 0
                    and not waiting_for_approval
                    and (active or resident)
                    and state['open_goal_ids']
                    and self.clock() - last_planner_at >= self.planner_heartbeat_seconds
                )
                if (planning is None and unplanned and pending
                        and self.planner_coalesce_seconds):
                    if state['worker_revision'] != coalesce_revision:
                        coalesce_revision = state['worker_revision']
                        coalesce_until = monotonic() + self.planner_coalesce_seconds
                    remaining = coalesce_until - monotonic()
                    if remaining > 0:
                        wait(pending, timeout=min(remaining, 0.05),
                             return_when=FIRST_COMPLETED)
                        continue
                control_steers = self.control.drain_steers() if self.control is not None else []
                for steer_text in control_steers:
                    if not self.store.queued_instruction_count(task_id):
                        try:
                            self.store.add_instruction(task_id, steer_text)
                        except ValueError:
                            pass
                steering = state['status'] != 'paused' and self.store.queued_instruction_count(task_id) > 0
                if (planning is None and state['open_goal_ids']
                        and planner_calls < max_planner_calls
                        and (steering or (state['worker_revision'], state['pause_generation']) != failed_planner_state)
                        and (steering or unplanned or (not active and state['planner_revision'] == 0)
                             or heartbeat_due or force_replan is not None)):
                    try:
                        deadline = self.store.stamp_first_run(task_id, now=self.clock())
                    except ValueError:
                        current = self.store.show(task_id)
                        if (current['status'] in ('paused', 'done', 'failed', 'timeout')
                                or current['pause_generation'] != state['pause_generation']):
                            continue
                        raise
                    if deadline is not None and self.clock() >= deadline:
                        continue
                    claimed, set_aside = self.store.claim_instructions(task_id)
                    planning_state = self._planning_state(task_id, force_replan)
                    if claimed:
                        planning_state['operator_instructions'] = claimed
                        planning_state['set_aside_intents'] = set_aside
                        planning_steer = [item['id'] for item in claimed]
                    force_replan = None
                    planning = (_start_call(self.planner, planning_state),
                                planning_state['worker_revision'],
                                planning_state['pause_generation'])
                    last_planner_at = self.clock()
                    planner_calls += 1
                    continue

                for slot_owner in slot_owners:
                    if not unbounded_steps and action_steps >= effective_max_steps:
                        break
                    if any(assigned == slot_owner for _, assigned, _ in pending.values()):
                        continue
                    try:
                        deadline = self.store.stamp_first_run(task_id, now=self.clock())
                    except ValueError:
                        current = self.store.show(task_id)
                        if (current['status'] in ('paused', 'done', 'failed', 'timeout')
                                or current['pause_generation'] != state['pause_generation']):
                            break
                        raise
                    if deadline is not None and self.clock() >= deadline:
                        break
                    if stalled or (self.budget_gate is not None and self.budget_gate()):
                        break
                    intent = self.store.claim_next(task_id, slot_owner, eligible=self.eligibility,
                                                   weights=self.schedule_weights)
                    if intent is None:
                        break
                    context = WorkerContext(
                        task_id=task_id,
                        intent_id=intent['id'],
                        owner=slot_owner,
                        pause_generation=intent['pause_generation'],
                        _active=lambda intent_id=intent['id'], owner=slot_owner,
                        generation=intent['pause_generation']: self.store.worker_still_active(
                            task_id, intent_id, owner,
                            expected_pause_generation=generation,
                        ),
                        _control=self.control,
                    )
                    pending[_start_call(
                        invoke_worker, self.store.show(task_id), intent, context,
                    )] = (
                        intent['id'], slot_owner, intent['pause_generation'],
                    )
                    action_steps += 1

                if pending or planning is not None:
                    wait((*pending, *((planning[0],) if planning else ())),
                         timeout=0.1, return_when=FIRST_COMPLETED)
                    continue
                if resident:
                    wait((), timeout=min(0.1, self.planner_heartbeat_seconds))
                    continue
                if (deadline := self.store.show(task_id)['deadline_at']) is not None and self.clock() >= deadline:
                    continue
                if (state['open_goal_ids'] and planner_calls >= max_planner_calls
                        and (state['worker_revision'] > state['planner_revision']
                             or any(i['state'] == 'open' for i in state['intents']))):
                    # Keep the public termination vocabulary stable; the persisted
                    # execution metrics identify that the Planner-call budget, not
                    # the Worker action budget, was exhausted.
                    return finish('step_limit', limit_kind='planner_calls')
                status = self.store.show(task_id)['status']
                if status in ('paused', 'done', 'failed', 'timeout'):
                    continue
                if unbounded_steps and state['open_goal_ids'] and not active:
                    if failed_planner_state == (state['worker_revision'], state['pause_generation']):
                        return finish('stalled')
                    return finish('coverage_incomplete' if self.exhaustive_assessment
                                  else 'no_executable_intent')
                return finish('waiting')
        finally:
            calls = in_flight()
            if calls:
                remaining = (None if deadline is None else
                             max(0, deadline + TIMEOUT_SETTLEMENT_GRACE_SECONDS - self.clock()))
                _, unfinished = wait(calls, timeout=remaining)
                for future in unfinished:
                    future.cancel()
