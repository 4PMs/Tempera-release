# Tempera capability matrix

Snapshot: requested baseline commits `929fd68`, `dea77ad`, `0d43472`.
This matrix separates the legacy/1.0 paths from the new deterministic Pentest Agent
runtime. It does not authorize new tools or relax RoE.

| Capability | Tempera 1.0 / legacy path | Tempera 2.0 Pentest Agent run | Status |
|---|---|---|---|
| HTTP GET/HEAD observation | Recon scan, Surface planner and local assessment paths | `scoped_http_get` through `ActionBoundary` | Existing and connected |
| Diagnostic artifact reading | VM/report/import paths | `diagnostic_read_artifact` with integrity checks | Existing and connected |
| Generic HTTP request adapter | `ActionBoundary` supports typed method/body/header/query | Dispatcher supports `http_request`, but PentestAgent contract only parses read intents | Existing but not connected to new Agent |
| Authentication headers/cookies | Legacy LocalRun validates configured sessions and redacts secrets; Recon has explicit management adapters | New PentestAgent does not select authenticated/session intents | Existing, not connected to new Agent |
| Session management | Legacy runtime has `http_sessions`, cookies and secret redaction | New Worker transport uses per-call sessions; no cross-intent session contract | Partial |
| Access-control checks | Legacy policy/approval/HITL and surface classification identify login/admin surfaces | New run can observe authorized endpoints; no authenticated access-control workflow is selected by PentestAgent | Partial / not connected |
| Input validation | Legacy Surface planner preserves parameter metadata and offers benign query variants; ActionBoundary validates typed payloads | New Planner validates intent schema and URL/method; only read intents reach PentestAgent | Existing and partially connected |
| Multi-step workflow | Legacy operation/mission/local-run lifecycle and dependency structures exist | New Objective/Intent dependencies work; no authenticated business workflow executor is connected | Partial |
| POST/PUT/PATCH/DELETE | Legacy typed ActionBoundary and approval/resraint paths exist; POST candidates require approval | New PentestAgent does not propose or execute them | Intentional policy/runtime limitation |
| Browser interaction | No connected browser executor found in the assessed runtime; browser is a policy category only | Not supported by PentestAgent | Not supported / unverified |
| Kali tools (curl/ffuf/gobuster/nmap/sqlmap) | Capability registry records candidates; executors are not connected in this run | Not selected or executed by PentestAgent | Existing capability record, not connected |
| Recon asset discovery | `tempera_recon` resolves/scans authorized seed IPs and follows related assets | Not part of the new three-agent Pentest contract | Existing and separate path |
| VM/management inventory | Legacy adapters support explicitly configured Proxmox/VMware/SSH-style inventory with credentials and approval checks | Not part of new Pentest run | Existing and separate path |
| RoE / ActionBoundary | Existing scope, impact, approval, duplicate and evidence controls | Every new Worker action uses the same boundary and shared budget | Existing and connected |
| Finding verification | Rule/Hybrid verifier and Gateway post-run verification exist | Shadow only; Finding state is not changed automatically | Existing and connected with policy limit |

## Interpretation

The statement “Pentest Agent is GET/HEAD read-only” is accurate for the new deterministic
Pentest Agent contract, not for every Tempera runtime component. Broader legacy capabilities
exist, but several are proposal-only, approval-gated, or not connected to the new Agent run.
That separation is intentional: connecting a capability would require preserving the existing
Intent contract, RoE, ActionBoundary, approval conditions and shared budget.

## Verification boundary

No capability expansion was made for this audit. No credentials, API keys, browser data or
target data were added to the repository, Docker image, logs or tests.

## Single source and what a Run reports (Phase 4)

The supported set is defined once, in `tempera/agents/capability.py` (`CONTRACT`), and is written into every Run result as
`capability_contract`. Checks in `tests/test_objective_feasibility.py` compare it with
the tools the Strategy Agent offers and the Pentest Agent executes. Rows above marked "Existing, not connected" are **not**
current support, and the Console and reports must not show them as such.

A goal that needs something outside the table (a write method, a login, another origin) is not rewritten or dropped. The part
that cannot be checked stays unestablished and the goal is reported `inconclusive`. A read that the operator's approved scope
refuses is recorded as a blocked intent with the reason `policy_restricted:out_of_operator_scope`, and the goal is reported
`policy_limited` with reason `operator_scope: ...`. These two limits are different: one is the product, the other is policy.

Known gap: a goal that needs an unsupported capability is currently reported `inconclusive` with the generic reason of its
last completion claim; there is no dedicated "unsupported by this product" state yet.
