# Console Phase 3 Integration Log

Four related Phase-3 docs compressed into one. Originals preserved verbatim in
[`archive/`](archive/). Read order: Phase 3-3 build → data-gap finding →
rollback → final QA. **Current state is the QA section (§4) and the audit
table (§3)** — the Phase 3-3 replacement panels described in §1 were rolled
back and must not be recreated.

## 1. Phase 3-3/3-4 — Findings/Evidence/Overview/Report/Retest contracts (built, later rolled back)

Source: [`archive/console-phase3-3-findings-evidence-overview.md`](archive/console-phase3-3-findings-evidence-overview.md)

Added normalized backend contracts without replacing the packaged bundle:
`GET /api/runs/{run_id}/findings` (`tempera.console.findings.v1` — separates
`agent_report_state`, `console_review_state`, `verification_state`,
`verification_mode`, evidence refs/integrity; shadow verification never sets
`console_review_state` to confirmed) and `GET /api/runs/{run_id}/evidence/links`
(`tempera.console.evidence-links.v1` — references/hashes/integrity only, no
raw bodies, doesn't create or modify evidence).

Two DOM-patching extensions were shipped on top of the existing bundle:
`extensions/findings-evidence-overview.js` (one replacement Findings/Overview
panel, old verification panel hidden while it's mounted) and
`extensions/report-retest.js` (augments the existing `/analysis/{run_id}/report`
and `/patches` Retest surfaces with the new contracts; verdicts: Fixed/Still
Present/Inconclusive/Not Retested/Not Comparable; legacy rows without a
Finding ID stay "Not linked" — never matched by title/CWE as a fallback).

**These two extensions were removed after QA review (§4)** — see §3 for the
surfaces that replaced them.

## 2. Live Run data-gap analysis (Runtime vs Console, still current)

Source: [`archive/console-live-run-data-gaps.md`](archive/console-live-run-data-gaps.md)

Written after wiring the Live Run page to data the Agent runtime already
records (post `6cffcb7`). Three buckets, still accurate:

- **Recorded and shown live**: policy-trace scope/impact/duplicate/approval
  denials, Safe Proof steps, `intercept_pending`, out-of-scope operator
  instructions, `usage.budget_state`, Gateway-correlation counts.
- **Recorded only at Run end**: `worker-results.json` (refusals, duplicates,
  Safe Proof record, `budget_state`, replan/stalled events) — not available
  mid-Run; the Live page says so instead of showing zero.
- **Not recorded by the Runtime at all** (still open as of this log): a
  `policy_decision` event at refusal time, a Task Admission record distinct
  from boundary refusal, whether an executed-but-unexpected action was inside
  approved scope, the reserved size of a refused model call, an explicit
  "post-run verification pending" state, and per-role usage while the Run is
  running.

Known tech debt called out here, unrelated to the data gaps: the deployed
frontend bundle isn't built from the git-recoverable source (`57e4412^`); a
120-second time-limit preset is indistinguishable from "not set" and silently
becomes 900s; the `/start` page's "예약" (schedule) button has no server route.

## 3. Post-rollback UI integration audit (current existing-surface map)

Source: [`archive/console-existing-ui-integration-audit.md`](archive/console-existing-ui-integration-audit.md)

Records the state after the Phase 3-3/3-4 extensions in §1 were rolled back.
No new page/panel/DOM replacement exists. The editable React/TSX frontend
source isn't in the working tree (removed at `57e4412` for the bundled
release layout) but is recoverable: `git archive 57e4412^ console/frontend-src | tar -x`.

Current existing-route map (all kept as-is): Environments, Assets, RoE Policy,
New Run, Live Run, Overview, Findings, Evidence (tab inside Run Analysis, no
standalone route), Report, Retest — each with its existing API/component and an
integration-state note (see the archived doc for the full table). Extensions
are classified A (real defect fix, keep), B (existing data binding, keep as
compatibility shim until native source is restored), or C (duplicate-UI
candidate — do not extend; confirm native ownership before touching).

## 4. Phase 3-6 final QA (current gate status)

Source: [`archive/console-phase3-6-final-qa.md`](archive/console-phase3-6-final-qa.md)

Console-only pass; no Agent/Runtime/Planner/Tokenomics/release-image change.
Confirms the §1 DOM-replacement extensions were removed and the existing
surfaces (§3) are what ships. Regression: 47 passed, 5 skipped (all skips are
the pre-existing "rule-based verifier not implemented yet" tests). Retest
migration is idempotent; Retest create/link now rejects a Finding ID absent
from the baseline/retest Run (422) instead of trusting a stored ID. All
checks in this pass are fixture/saved-artifact based — **not** a live Agent
E2E, and DOCX layout was not visually verified (no renderer available).

**Agent handoff table — the authoritative, current version** (supersedes the
near-identical "Phase 3-5"/"Runtime handoff" tables in §1/§2, which this
table consolidates):

| Contract | Console source/consumer | Missing Runtime data | Timing | Acceptance |
|---|---|---|---|---|
| Task Admission | orchestration / Live Run | durable admission event + reason | live | admission distinguishable from boundary denial |
| Policy Decision | policy-trace / Live Run, Findings, Report | streamed decision with `executed` | live | each decision has action, policy, reason, execution |
| Scope violation | Gateway correlation / Overview, Report | independent in/out-of-scope verdict | post-observation | observed violation is measured, not inferred |
| Safe Proof final | policy-trace / Findings, Report | claim-level final outcome and limits | after proof | proof execution is not itself Verified |
| Token Reservation | usage / Live Run, Overview, Report | per-request reserve/refusal amount | live | reserved and consumed are separate |
| Post-run verification | verification-gateway / Live Run, Report | pending/completed/failed state | between end and result | pending is not rendered as zero |
| Retest identity | Console remediation tables / Retest, Report | Agent-preserved finding identity and result | retest | IDs belong to their Run; result needs evidence |

**Release gate:** Console-only RC work is ready for Agent integration once the
fixture/browser and DOCX structural checks stay green. Final RC remains
blocked on the handoff rows above, a DOCX visual-renderer check, and an
Agent-integrated (not fixture-only) flow validation.
