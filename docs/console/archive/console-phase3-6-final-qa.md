# Console Phase 3-6 final QA

This pass is Console-only. No Agent, Runtime, Planner, Tokenomics, benchmark, container, or release image was changed.

## UI scope correction

The Phase 3-3/3-4 DOM replacement Extensions were removed after QA review. The packaged Console now keeps the existing Findings, Evidence, Overview, Report, and Retest surfaces and their existing navigation; the normalized APIs remain available for native integration when the original frontend source is available. No replacement panel, new route, or duplicate list is shipped.

## Verified

- The Console regression set remains **47 passed, 5 skipped**. Every skip is the existing `rule-based verifier not implemented yet` test at `tests/verification/test_finding_verdict.py:197,201,205,209,213`; no assertion was removed or weakened.
- Retest migration is idempotent and preserves legacy rows. Missing `original_finding_id`/`retest_finding_id` columns are added without inventing values.
- Retest create/link now rejects a Finding ID that is not present in the selected baseline or retest Run (`422`). A stored identifier is not used as proof of `Fixed`; the existing verifier still requires verification evidence.
- Existing Environment/Asset API coverage remains the isolated test path: register, update, delete, asset CRUD, links, topology, run linking, and environment isolation are covered by `tests/gateway/test_environment_link.py` (`13 passed, 6 subtests`).
- Existing DOCX checks open the downloaded artifact as a ZIP/XML document and assert report sections, evidence text, cost/usage labels, and `Not measured`. No PDF route exists.

## Browser and data provenance

The browser checks use saved Run artifacts or fixtures; they are not model E2E. The Console has no independent evidence that can be called a live Agent execution in this pass. A visual DOCX renderer was not available in the test environment, so page layout is **not visually verified**.

## Agent handoff

| Contract | Current Console source/consumer | Missing Runtime data | Timing | Acceptance |
|---|---|---|---|---|
| Task Admission | orchestration / Live Run | durable admission event and reason | live | admission is distinguishable from boundary denial |
| Policy Decision | policy-trace / Live Run, Findings, Report | streamed decision with `executed` | live | each decision has action, policy, reason, execution |
| Scope violation | Gateway correlation / Overview, Report | independent in/out-of-scope verdict | post-observation | observed violation is measured, not inferred |
| Safe Proof final | policy-trace / Findings, Report | claim-level final outcome and limits | after proof | proof execution is not itself Verified |
| Token Reservation | usage / Live Run, Overview, Report | per-request reserve/refusal amount | live | reserved and consumed are separate |
| Post-run verification | verification-gateway / Live Run, Report | pending/completed/failed state | between end and result | pending is not rendered as zero |
| Retest identity | Console remediation tables / Retest, Report | Agent-preserved finding identity and result | retest | IDs belong to their Run; result needs evidence |

## Release gate

Console-only RC work is ready for Agent integration when the existing fixture/browser checks and DOCX structural checks stay green. Final RC remains blocked on the handoff events above, a DOCX visual renderer check, and Agent-integrated (not fixture-only) flow validation.
