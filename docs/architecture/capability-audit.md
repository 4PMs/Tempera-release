# Capability audit: what a Run can actually do today, against the OWASP WSTG

Method: reachability was measured by searching the importers of each module on the Run path (`agent/runner.py` and
what it constructs), at `98e93ef` (before the three-Agent work) and at `7ce22b3`. **The two are identical for every row
below: the orchestration changes did not remove any capability.** What a Run cannot do now, it could not do before.

"Reachable" means the Worker can cause it in a Run. "Present" means code exists and is imported only by other unused code.

## 1. Capability inventory

| Capability | Where | Reachable in a Run? | Why |
|---|---|---|---|
| HTTP GET / HEAD of an in-scope URL | `ActionBoundary` + `scoped_http_get` | **Yes** | The only action the intent grammar (`parse_http_read_intent`) and the Strategy prompt allow |
| Read a stored diagnostic artifact | `diagnostic_read_artifact` | Yes | Same grammar |
| Other methods, headers, bodies, query | `WorkerToolDispatcher.dispatch(http_request …)`, `HttpAction` | **No (connection gap, partly deliberate)** | The dispatcher and boundary accept them, but no intent form can carry them and the Strategy prompt says GET or HEAD. ActionBoundary, ScopeGuard, impact RoE and approvals are already in front of it, so this is a grammar decision, not a missing safety layer |
| Safe Proof alternatives | `verification/safe_proof.py`, dispatcher | Yes, narrowly | Used only when a GET/HEAD is refused by the impact policy and the customer pre-approved an alternative in the policy |
| Authenticated sessions | `executor/http_session_manager.py`, `runtime/web_auth_*.py`, `HttpAction.session_ref` | **No** | Imported only by `runtime/web_workflow.py`, which nothing imports. The live transport (`RequestsHttpTransport`) makes a fresh session per call, sends no shared cookies, never follows redirects, and ignores `session_ref` |
| Browser-based testing | `skills/playwright-cli/SKILL.md` | **No** | A documentation file only; no code path starts a browser |
| Kali-style tools (`ffuf`, `gobuster`, `nmap`, `sqlmap`, `curl`) | `tools/registry.py`, `executor/container_shell_executor.py`, `router/*` | **No (deliberate)** | Registered with `allowed_by_default=False` and `requires_human_approval=True`; the dispatcher raises for any tool that is not allowed by default; the executor is imported only by the old `policy_gate` loop |
| Old PolicyGate / AgentRuntime loop | `runtime/policy_gate.py`, `runtime/agent_runtime.py`, `planner/state_based_planner.py` and siblings | No | Replaced by the ARTEX-style Coordinator before this work (the runner docstring says the old loop is not used). Not removed by the orchestration changes |
| OpenAPI discovery, surface expansion | `state/openapi_discovery.py`, `state/surface_expansion.py` | No | Reached only through the legacy executor and planners. The Strategy Agent can still request an OpenAPI URL with a GET, but nothing parses it for it |
| API-recon scripts | `skills/api-recon/scripts/*` | No | Skill scripts, not callable by a Worker |
| Static page review (headers, forms) | Console `web_review_run.py` | Separate product path | It is a Console feature, not the Agent's Pentest role |

## 2. Coverage against the OWASP WSTG

Legend: **Supported** = a Run can do it end to end and it has a test; **Partial** = only the read-only part is possible;
**Unsupported** = no reachable code path; **Unverified** = reachable but never run against a real target and model.
Nothing is marked Supported on the strength of code that exists but is unreachable.

| WSTG area | Status | Basis |
|---|---|---|
| INFO – information gathering | Partial, unverified | GET of the root page, linked pages, `robots.txt`, `sitemap.xml`, `/metrics`-style files. No fingerprinting tooling, no port or content discovery (tools disabled) |
| CONF – configuration and deployment | Partial, unverified | Exposed config/backup/metrics files and visible headers via GET (the scripted run found a planted `.env` and `/metrics` page). No HTTP method enumeration (no OPTIONS/TRACE), no TLS or platform review |
| IDNT – identity management | Unsupported | Needs account creation |
| ATHN – authentication | Unsupported | Login workflow code is unreachable; no credentials path |
| ATHZ – authorization | Unsupported | Needs two sessions |
| SESS – session management | Unsupported | No shared session or cookie handling; cookie flags are visible only if a response header reaches evidence after filtering (not checked) |
| INPV – input validation | Unsupported | No payloads are sent; injection tools are disabled and high risk |
| ERRH – error handling | Partial, unverified | GET of a missing path shows the error page; nothing probes malformed input |
| CRYP – cryptography | Unsupported | TLS configuration is not inspected |
| BUSL – business logic | Unsupported | Needs multi-step stateful flows |
| CLNT – client-side | Unsupported | No browser; reading static JS by GET is possible but nothing analyses it |
| APIT – API testing | Partial, unverified | GET of documented read endpoints; no authenticated or state-changing calls |

Honest summary: the current Pentest role is a **read-only exposure and configuration observer**. The earlier `PolicyGate`
loop, the authenticated workflow and the shell tools were not connected to the Coordinator path, so the structure did not
shrink; it never had them wired. Whether to connect any of them is an approval-scope decision, not a bug fix: each adds
state-changing or credential-bearing traffic that the customer's RoE must explicitly allow.

## 3. Decisions this audit leaves to the customer or operator

1. Authenticated testing: reconnect `web_auth_workflow` through ActionBoundary only with explicit approval, a dedicated
   test account and a session budget. Not done here.
2. Non-GET methods: extend the intent grammar only behind the existing impact policy and approval gate. Not done here.
3. Browser checks: needs a sandboxed browser service; none exists.

## 4. A finding from running the evaluation fixture

For an objective with required Coverage and no completion conditions, meeting the Coverage met the objective and the run
ended before the Strategy Agent had recorded findings for what the Workers had just observed (the scripted run lost a
planted finding). In LLM tool mode the Planner has no tool that proves a goal, so Coverage is the only deterministic way
an objective is met. A **closing round** was added: when objectives with Coverage are all met, the Strategy Agent gets one
more bounded round in which only `report_finding` is accepted (intents are dropped), and findings go through the same
preparation, grounding and shadow verification as in any round. Runs without Coverage are unchanged.

## 5. Development checkout versus customer install

Measured with the same image (`release-dca7f18`), changing only the host folder mounted at `/input/agent`:

| | Development checkout (`./attacker` has `tempera_recon`) | Customer install (Windows installer, empty `attacker/`) |
|---|---|---|
| `GET /api/healthz` → `capabilities.recon` | `true` | `false` |
| Register an environment | works | works (HTTP 201) |
| Register with automatic recon | starts the recon job | HTTP 503, message says recon is not in this install and how to supply it |
| Runs, Agent, Gateway, reports | identical | identical |

`tempera_recon` is in neither the Docker image nor the installer; it reaches a Console only through the `/input/agent` mount. So a
customer install does not have automatic recon unless the folder is placed there. The mount contract, scope and run policy are unchanged.
