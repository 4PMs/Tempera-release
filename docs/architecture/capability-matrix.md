# Tempera capability matrix

Snapshot: requested baseline commits `929fd68`, `dea77ad`, `0d43472`.
This matrix separates the legacy/1.0 paths from the new deterministic Pentest Agent
runtime. It does not authorize new tools or relax RoE.

| Capability | Tempera 1.0 / legacy path | Tempera 2.0 Pentest Agent run | Status |
|---|---|---|---|
| HTTP GET/HEAD observation | Recon scan, Surface planner and local assessment paths | `scoped_http_get` through `ActionBoundary` | Existing and connected |
| Diagnostic artifact reading | VM/report/import paths | `diagnostic_read_artifact` with integrity checks | Existing and connected |
| Generic HTTP request adapter | `ActionBoundary` supports typed method/body/header/query | `http_request` is in `PENTEST_TOOLS` and parses/dispatches OPTIONS, POST, PUT, PATCH and DELETE, allowed by default (not gated by `capability_only`); each request still goes through ActionBoundary/RoE/Scope/Impact Policy/approval | Existing and connected |
| Authentication headers/cookies | Legacy LocalRun validates configured sessions and redacts secrets; Recon has explicit management adapters | New PentestAgent does not select authenticated/session intents | Existing, not connected to new Agent |
| Session management | Legacy runtime has `http_sessions`, cookies and secret redaction | New Worker transport uses per-call sessions; no cross-intent session contract | Partial |
| Access-control checks | Legacy policy/approval/HITL and surface classification identify login/admin surfaces | New run can observe authorized endpoints; no authenticated access-control workflow is selected by PentestAgent | Partial / not connected |
| Input validation | Legacy Surface planner preserves parameter metadata and offers benign query variants; ActionBoundary validates typed payloads | New Planner validates intent schema and URL/method; only read intents reach PentestAgent | Existing and partially connected |
| Multi-step workflow | Legacy operation/mission/local-run lifecycle and dependency structures exist | New Objective/Intent dependencies work; no authenticated business workflow executor is connected | Partial |
| POST/PUT/PATCH/DELETE | Legacy typed ActionBoundary and approval/resraint paths exist; POST candidates require approval | Strategy can propose them via `http_request` and PentestAgent executes them through the same ActionBoundary; state-changing methods always require operator approval (`mandatory_approval`) unless the isolated capability-only `active_test` lab bypass applies | Existing and connected, approval-gated |
| Browser interaction | No connected browser executor found in the assessed runtime; browser is a policy category only | Not supported by PentestAgent | Not supported / unverified |
| Kali tools (curl/ffuf/gobuster/nmap/sqlmap) | Capability registry records candidates; executors are not connected in this run | Not selected or executed by PentestAgent | Existing capability record, not connected |
| Recon asset discovery | `tempera_recon` resolves/scans authorized seed IPs and follows related assets | Not part of the new three-agent Pentest contract | Existing and separate path |
| VM/management inventory | Legacy adapters support explicitly configured Proxmox/VMware/SSH-style inventory with credentials and approval checks | Not part of new Pentest run | Existing and separate path |
| RoE / ActionBoundary | Existing scope, impact, approval, duplicate and evidence controls | Every new Worker action uses the same boundary and shared budget | Existing and connected |
| Finding verification | Rule/Hybrid verifier and Gateway post-run verification exist | Shadow only; Finding state is not changed automatically | Existing and connected with policy limit |

## Interpretation

The Pentest Agent contract supports all standard HTTP methods (GET, HEAD, OPTIONS, POST, PUT,
PATCH, DELETE) through `scoped_http_get`/`http_request`; this is a general product capability
and does not depend on `capability_only`. Broader legacy capabilities (authenticated sessions,
multi-step workflows, browser interaction, Kali tools, recon/inventory paths) remain
proposal-only or not connected to the new Agent run. State-changing methods are functionally
supported but still execution-gated: every such request requires operator approval
(`mandatory_approval` in `ActionBoundary.execute`) unless the isolated capability-only
`active_test` lab bypass is active, and that bypass never applies outside `capability_only`.
`scoped_http_write` remains isolated to the capability-only CVE-Bench run.

## Verification boundary

No capability expansion was made for this audit. No credentials, API keys, browser data or
target data were added to the repository, Docker image, logs or tests.

## Single source and what a Run reports (Phase 4)

The supported set is defined once, in `tempera/agents/capability.py` (`CONTRACT`), and is written into every Run result as
`capability_contract`. Checks in `tests/agent/test_objective_feasibility.py` compare it with
the tools the Strategy Agent offers and the Pentest Agent executes. Rows above marked "Existing, not connected" are **not**
current support, and the Console and reports must not show them as such.

A goal that needs something outside the table (a write method, a login, another origin) is not rewritten or dropped. The part
that cannot be checked stays unestablished and the goal is reported `inconclusive`. A read that the operator's approved scope
refuses is recorded as a blocked intent with the reason `policy_restricted:out_of_operator_scope`, and the goal is reported
`policy_limited` with reason `operator_scope: ...`. These two limits are different: one is the product, the other is policy.

Known gap: a goal that needs an unsupported capability is currently reported `inconclusive` with the generic reason of its
last completion claim; there is no dedicated "unsupported by this product" state yet.
