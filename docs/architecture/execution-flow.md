# Execution flow

Traced from `apps/console/backend/runs/local_orchestrator.py` and `agent/runner.py`. Only steps present in
code are drawn; unconnected parts are marked.

```mermaid
flowchart TD
    UI[Console UI / API] --> LO[LocalOrchestrator.start<br/>apps/console/backend/runs/local_orchestrator.py]
    LO -->|ensure session| GCC[GatewayControllerClient<br/>separate process]
    LO -->|launch| RUN[tempera.agent.runner<br/>run task]
    RUN --> TS[(TaskStore SQLite<br/>goals, intents, edges, actions, evidence)]
    RUN --> AB[ActionBoundary<br/>ScopeGuard, impact RoE, HITL/AITL,<br/>response filter, Safe Proof]
    RUN --> TC[TaskCoordinator._run_pool<br/>deterministic]
    TC -->|new observation / heartbeat / deadline| PL[AssessmentPlanner<br/>LLM Strategy role]
    PL -->|intents + contracts, proofs, findings| TC
    TC -->|apply_plan: validate, dedupe, cycle check| TS
    TC -->|claim_next: priority DESC, depends_on gate| W[Worker slots owner#1..N]
    W -->|WorkerToolDispatcher| AB
    AB -->|filtered response| EV[EvidenceStore]
    W -->|WorkerResult| TC
    TC -->|settle| IC[judge_completion<br/>independent intent check]
    IC -->|complete or blocked + reason| TS
    TC -->|prepared findings| SV[RuleBasedVerifier<br/>shadow only]
    EV --> TS
    TS -->|terminal status, termination_reason| RUN
    RUN --> OUT[run artifacts: run.json, report.json]
    LO -->|finalize + seal| GCC
    GCC --> GE[(Gateway evidence<br/>read-only for Console)]
    OUT --> CON[Console readers: orchestration_view, reports]
    GE --> CON
    VA[VerificationAgent enforced mode]:::missing -.not connected.-> TC
    classDef missing stroke-dasharray: 5 5,fill:#fff3f3
```

## Per-round behaviour of the coordinator

```mermaid
sequenceDiagram
    participant C as TaskCoordinator
    participant S as TaskStore
    participant P as Planner (LLM)
    participant W as Worker slots
    participant J as judge_completion
    C->>P: state (first run, new observation, heartbeat)
    P-->>C: PlanResult(intents, proofs, findings)
    C->>S: apply_plan (reject duplicates, cycles, out-of-scope)
    loop each idle slot
        C->>S: claim_next(owner)
        S-->>C: highest-priority intent whose dependencies are done
        C->>W: run intent via ActionBoundary
    end
    W-->>C: WorkerResult(done|blocked)
    C->>J: observations of this intent vs its contract
    J-->>C: complete, or blocked with reason
    C->>S: apply_worker_result
    Note over C,P: worker_revision > planner_revision triggers the next Planner call
```

Termination: no open goal → `done`; deadline → final Planner judgement then `timeout`/`done`; operator stop,
token budget, provider failure, policy block, `safety_step_limit` (ceiling 1000), `no_executable_intent`,
`stalled` (Planner failed with no new observation).

Two parallel launch paths exist: the local subprocess path above, and a remote Coordinator mode
(`apps/console/backend/runs/coordinator_client.py`), selected by `TEMPERA_EXECUTION_MODE`. Only the local path
was traced.
