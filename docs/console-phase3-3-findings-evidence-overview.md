# Console Phase 3-3: Findings, Evidence, Overview

## 조사 결과

| 페이지 | 현재 상태 | 실제 연결 | 이번 단계 판단 |
|---|---|---|---|
| Environments | 구현 완료 | `/api/environments`, asset discovery/topology | 유지 |
| RoE Policy | 구현 완료 | RoE routes and contract preview | 유지 |
| New Run | 구현 완료 | `/api/runs/contract-preview`, `/api/runs/batch`, `/api/runs/draft` | 유지 |
| Live Run | 부분 구현 | `/orchestration`, `/policy-trace`, `/usage`, stream/control APIs | Runtime 종료 기록과 실시간 기록을 계속 구분 |
| Findings | 부분 구현 | `/api/environments/{name}/findings`, `/api/runs/{id}/weaknesses`, finding verification | 새 정규화 계약 추가 |
| Evidence | 부분 구현 | `/evidence`, `/gateway-evidence`, `/gateway-events`, `/integrity`, artifacts | 참조 관계 전용 API 추가 |
| Overview | 부분 구현 | `/api/overview` | 측정되지 않은 값의 `null`/상태 보존 |
| Assets | 구현 완료 | environment assets, links, topology | 유지 |
| Retest | 부분 구현 | existing retest/run linkage and report data | 전체 엔진 재작성 안 함 |
| Report | 부분 구현 | `/api/runs/{id}/report`, DOCX export, draft | Findings/Evidence 원천을 분리한 채 기존 엔진 유지 |

Frontend is a packaged bundle plus `extensions/*.js`; there is no recoverable application source in this checkout. Existing extensions already render the prior verification and overview additions. This phase adds the backend contract without replacing the bundle or changing its hash manifest.

## Phase 3-3B UI integration

`extensions/findings-evidence-overview.js` connects the existing Run analysis Findings surface to the normalized Findings contract, and connects the existing Overview surface to `/api/overview` plus the environment Findings aggregate. It adds one replacement panel, not a second Findings list; the older verification panel is hidden while the normalized panel is mounted and restored on navigation.

The bundle router has no standalone `/evidence` page. The existing Run analysis has an `Evidence` tab, but its route is handled inside the Run analysis view rather than by a separate path. The extension supports `/analysis/{run_id}/evidence` for direct links from a Finding; if the original source is recovered, this should be moved into the native tab route instead of adding another router page.

## Findings 계약

`GET /api/runs/{run_id}/findings` returns `tempera.console.findings.v1`.

- `agent_report_state`: the Agent's report only
- `console_review_state`: operator/Console disposition only
- `verification_state`: `verified`, `inconclusive`, `refuted`, or `not_verified` from the verifier
- `verification_mode`: `shadow` when the shadow record says so
- `verification_level`, `claim_validity`, `reachability`, `actual_impact`
- `evidence_refs`, `evidence_integrity`, `gateway_evidence`, `safe_proof`
- `cve`, `cwe`, `remediation`

Shadow verification never sets `console_review_state` to confirmed. Safe Proof is exposed as a recorded item and never promoted to verified by this view. Missing evidence remains `not_verified` or `null`; it is not treated as a false positive.

## Evidence 계약

`GET /api/runs/{run_id}/evidence/links` returns `tempera.console.evidence-links.v1`. It contains references, timestamps, action/finding links, hashes, Gateway/archive integrity, and independent verification state. It does not create or modify evidence and does not include raw request/response bodies.

## Runtime handoff

The current data-gap document remains authoritative for missing live events. Agent owners still need to add a durable `policy_decision` event and separate Task Admission record if the Live Run page must show those facts before Run completion. Reserved refused-call size, executed scope deviation, pending post-run verification, and per-role live usage remain unmeasured until Runtime records them.

## Phase 3-4 Report and Retest integration

The packaged Report surface is preserved. `extensions/report-retest.js` augments `/analysis/{run_id}/report` with the persisted report, normalized Findings, Evidence Links, the existing DOCX export link, and recorded coverage/RoE/Safe Proof values. It does not generate narrative or fill missing measurements. Existing report generation remains `GET /api/runs/{run_id}/report`; export remains `GET /api/runs/{run_id}/report/export.docx`. No PDF route was found.

The native `/patches` surface remains the Retest entry point. The extension reads `/api/remediations` and `/api/remediations/{remediation_id}/verification`, linking only the stored baseline and retest Run IDs. Verdicts are displayed as Fixed (`verified`), Still Present (`regression`), Inconclusive, Not Retested, or Not Comparable. The current remediation contract has no original Finding identifier; the UI therefore shows `Not linked` instead of matching by title/CWE. A future contract should persist `original_finding_id` (and, where needed, `retest_finding_id`) before Console can provide a finding-level Retest mapping.

