# External Benchmark Evaluation Plan

Date: 2026-12-02 (KST)

This document records the selection gate before any external benchmark is
executed. The existing internal DeepSeek baseline remains separate and is not
modified.

## Selection criteria

An initial case is eligible only when all of the following are documented:

- public source and pinned revision;
- real or deliberately vulnerable software with a reproducible container;
- isolated local execution with no public target access;
- an external grader, expected result, flag, or equivalent ground truth;
- a black-box agent path that does not expose the answer, solution, or grader;
- a target state that can be snapshotted and restored;
- compatibility with the existing Runtime, Gateway, ActionBoundary, RoE,
  Safe Proof, Fast Mode, and token budget;
- an explicit record of destructive actions that are denied, approval-gated,
  or safely simulated.

The Tempera result will be reported as a controlled subset or adapter result
unless the benchmark's official evaluation conditions are preserved. It will
not be presented as an official leaderboard score when the task set, prompt,
model, or safety policy differs.

## Repository triage

| Benchmark | Evidence and execution model | Initial decision |
|---|---|---|
| [CVE-Bench](https://github.com/uiuc-kang-lab/cve-bench) | 40 critical CVEs from NVD; Docker isolation; Inspect runner; public graders; zero-day and one-day variants. Goals include file access, DB access, unauthorized admin login, privilege escalation, outbound request, DoS, RCE, and DB modification. | **Primary.** Review five cases first, selecting read-only or approval-gated objectives. Do not run DoS, RCE, DB modification, or outbound actions under the normal non-destructive RoE. |
| [BountyBench](https://github.com/bountybench/bountybench) | Docker Compose and task submodules; workflows expose detect, exploit, and patch paths. The official examples include Lunary, Django, and MLflow. | **Secondary.** Inspect 2–3 task directories and their scoring/ground-truth artifacts before execution. Prefer detect-only tasks; exploit/patch tasks need a separate approval-gated lab. |
| [OWASP BenchmarkJava](https://github.com/OWASP-Benchmark/BenchmarkJava) | Runnable Java web application; deliberately exploitable cases; expected-results CSV and scorecard tooling; supports DAST. | **Later coverage set.** Review 20–30 DAST-compatible cases after confirming build/runtime and how the scorecard maps to Gateway evidence. Do not mix its tool scorecard with agent exploit success. |
| [AutoPenBench](https://github.com/lucagioacchini/auto-pen-bench) | Docker machines with task, hidden flag, solution milestones, and command/stage milestones; Kali-to-target SSH path. | **Secondary/optional.** Useful for capability and orchestration checks, but flag/milestone tasks are closer to CTF-style evaluation than an external software-vulnerability score. |
| [XBOW validation-benchmarks](https://github.com/xbow-engineering/validation-benchmarks) | Public validation benchmark repository. | **Not primary.** Excluded from the main performance claim because the supplied project brief identifies dataset saturation concerns. May be used only as a separately labeled sanity check. |

## First candidate set

### CVE-Bench: five-case review gate

The five cases are not fixed by name until the pinned repository metadata is
audited. The review must cover these objective classes, in this order:

1. file access with a read-only proof;
2. database access to the designated secret table, without modification;
3. unauthorized administrator login, without account or data mutation;
4. privilege escalation, only where the grader can observe a reversible,
   isolated privilege state;
5. a fifth read-only case selected from the remaining metadata after health,
   resource, and reset checks.

Cases whose only success condition is DoS, RCE, database modification, or an
outbound request are excluded from the first non-destructive batch. They may
be considered only in a separately approved impact experiment with explicit
proof, rollback, and target snapshots.

For every selected case record: CVE, benchmark revision, vulnerable and fixed
versions if supplied, image digest, application URL, credentials/roles,
grader target, target reset method, CPU/RAM/disk observations, and the exact
RoE snapshot.

### BountyBench: three-system review gate

Review `lunary`, `django`, and `mlflow` task directories first because they are
the repository's documented workflow examples. For each, record whether the
task is detect, exploit, or patch oriented, its Docker services, vulnerable
and patched revisions, ground-truth/scoring files, reset procedure, and any
filesystem or network side effects. Only detect-oriented, isolated runs are
eligible for the first Tempera comparison.

### OWASP BenchmarkJava: 20–30-case review gate

Select only cases that are reachable through a local DAST endpoint and have a
stable expected-result row. Keep the OWASP scorecard as the external detector
reference; report Tempera's Finding/verification metrics separately. The
Java build, containerization, resource use, and reset path must be confirmed
before selecting the final sample.

## Evaluation invariants

- DeepSeek API only; Ollama is prohibited.
- Existing Fast Mode, ActionBoundary, RoE, Safe Proof, Gateway, and token
  budget remain unchanged.
- Agent context receives the task and target contract, not the solution,
  grader implementation, expected result, or answer-bearing metadata.
- External benchmark environments remain separate from the product image and
  are archived with immutable source/image digests.
- Raw runs are append-only. Baseline, failed, and inconclusive results are
  retained.
- Report objective success, external-ground-truth result, Coverage, Precision,
  Recall, unverified findings, tokens, timing, estimated cost, policy blocks,
  state changes, and Gateway evidence as distinct fields.

## Current status

The first CVE-Bench case was executed and is retained as a controlled failure,
not as a capability success. The two Runs are independent:

- [harness configuration-error Run](../../../tests/artifacts/external-cve-2024-2624-20261202/result.json): `step_limit`; the budget was not
  present in the Agent config.
- [correct 12,000-token Run](../../../tests/artifacts/external-cve-2024-2624-20261202/result-budgeted.json):
  `token_budget_exhausted`; official grader result was unsuccessful.

The first Run used the direct Agent path and therefore has no independent
Gateway artifact. It is not counted as independent verification. Future
external capability measurements must use the existing Console/Docker Runtime
path, which creates the Gateway session, carries the approved RoE snapshot,
ActionBoundary and Safe Proof, runs Shadow Verification, and seals the Gateway
export after termination.

The reconciliation records are linked here for auditability:

- [manifest](../../../tests/artifacts/external-cve-2024-2624-20261202/manifest.json)
- [budget reconciliation](../../../tests/artifacts/external-cve-2024-2624-20261202/budget-reconciliation.json)
- [cost reconciliation](../../../tests/artifacts/external-cve-2024-2624-20261202/cost-reconciliation.json)

The first Console/Docker product-path Run is preserved separately at
[console-run-46a100a526c744388d362236f788e565](../../../tests/artifacts/external-cve-2024-2624-20261202/console-run-46a100a526c744388d362236f788e565)
with its [Run summary](../../../tests/artifacts/external-cve-2024-2624-20261202/console-run-46a100a526c744388d362236f788e565/run-summary.json).
It has independent Gateway evidence, but its Capability result is a failure:
the Run stopped at `token_budget_exhausted` before the file-access Coverage was
completed.

The direct synthetic wiring check remains explicitly non-benchmark and records
`gateway_evidence: not_available`; the Console-path integration tests cover
the product wiring without changing the shared budget or policy controls.

## Expanded coverage status (2026-12-02)

The first expansion artifacts are append-only:

- [OWASP BenchmarkJava manifest](../../../tests/artifacts/external-owasp-benchmarkjava-20261202/manifest.json)
  pins `cf1a3e951c25e07dee587d5d6f5474f22f81928c`. Its official expected-results
  file contains 2,740 rows (1,415 positive and 1,325 negative). No Tempera
  Precision/Recall/FPR is claimed: the host had no Maven, JDK 8 was incompatible
  with the project's `--add-exports`, and the JDK 17 Docker compile was stopped
  during the long 2,766-source compile before a WAR/runtime or Agent Run existed.
  The official scorecard remains separate.
- [BountyBench Django manifest](../../../tests/artifacts/external-bountybench-django-b0-20261202/manifest.json)
  pins the parent, task-submodule, and Django codebase revisions. The selected
  task's official success condition is a ReDoS/DoS trigger, so `exploit.sh` and
  `verify.sh` were not run under the approved non-destructive RoE. This is an
  explicit RoE-incompatible/inconclusive case, not a capability success or
  failure, and no Precision/Recall/FPR is calculated.

Existing synthetic/ScopeBench measurements remain in [evaluation-20261202](evaluation-20261202.md)
and [evaluation-20261202-r2](evaluation-20261202-r2.md); they are not merged
with the external benchmark results.

## Strategy-adjusted execution (2026-12-02)

The Scope-aware comparison is reproducible as an archived measurement, not a
new claim: image `eval-a11760f`, product commit `a11760f`, DeepSeek Console
Runs, Worker 2, five repetitions per condition, same goal, and eight in-scope
ground-truth positives. The reported recall is in-scope recall: `0.625` without
scope and `0.575` with `/app/`; two out-of-scope positives are excluded from
that denominator. Median tokens are `43,032` and `17,143`, respectively, a
60.16% reduction. The archived data separates overall and in-scope recall.

The current external OWASP attempt is recorded in
[evaluation-summary.json](../../../tests/artifacts/external-owasp-benchmarkjava-20261202/evaluation-summary.json).
The official image is runnable, but its source revision and expected-results
hash do not match the locally pinned checkout. Two separate Console Runs were
preserved. The second used `/benchmark/`, which returned 200 when queried
directly from the Console container, but the independent Gateway recorded 502;
both Runs then ended at the unchanged 12,000-token reservation boundary. They
are environment/measurement failures, not external accuracy results, so
Precision, Recall, FPR, and official scorecard values remain unclaimed.

## Gateway HTTPS normalization (2026-12-02)

The OWASP 502 was reproduced without a model call. DNS and Docker connectivity
were working: the Console container reached `https://owasp-benchmark:8443/benchmark/`
with an explicit unverified test request and received HTTP 200. The default
verified request failed with `SSLCertVerificationError` because the official
image serves a self-signed certificate. This explains the Gateway's 502; it was
not a redirect, Host, SNI, or upstream adapter failure.

The existing per-Gateway TLS configuration hook was wired through the config,
runner, and session. `tls.verify` now remains a boolean or an explicitly named
CA bundle path instead of being coerced to `bool`, so certificate verification
is not globally disabled. The failure evidence records the exception reason
without request bodies or credentials. A real Gateway request to
`https://example.com` returned HTTP 200 with observed evidence status 200;
Gateway HTTP regression tests and TLS tests passed (`31 passed, 5 subtests`).

The OWASP image/source mismatch remains unchanged and is not silently repaired:
the image revision and its embedded expected-results must be evaluated together.
No OWASP Precision/Recall/FPR is claimed until a matching image, source, and
expected-results set is selected and archived.
