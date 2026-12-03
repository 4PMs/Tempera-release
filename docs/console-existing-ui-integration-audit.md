# Console existing UI integration audit

This audit records the post-rollback state. No new page, panel, card, DOM replacement, or frontend redesign is introduced by this phase.

## Frontend source

The release checkout contains the built Console under `apps/console/frontend` and its deployed `extensions/` compatibility scripts. The editable React/TSX source is not present in the current tree because commit `57e4412` removed `console/frontend-src` for the bundled release layout. It is recoverable from Git at `57e4412^:console/frontend-src` (743 tracked files), including `package.json`, `package-lock.json`, Vite/TypeScript source, routes, API client, Playwright config, and component source. The current bundle contains no `.map` files and no current package/build configuration.

Recovery command for a separate working copy, not for the release tree:

```text
git archive 57e4412^ console/frontend-src | tar -x
```

Until that source is restored into an intentional frontend workspace, existing bundle routes and existing extensions are the compatibility boundary.

## Existing route and data map

| Surface | Existing route/component | Existing API/data source | Integration state |
|---|---|---|---|
| Environments | `/environments`, `EnvironmentsPage-*`, `EnvironmentDetailPage-*` | `/api/environments`, `/api/environments/{name}`, readiness, assets, topology | Existing native route; keep. |
| Assets | Environment detail Assets tab and `AssetGraphPage-*`/`AssetTopologyView-*` | environment assets, links, topology APIs | Existing native route; keep. Do not add a separate Asset page. |
| RoE Policy | `/roe`, `RoePage-*`, existing RoE extensions | `/api/roe`, approval, impact preview, compliance | Existing route plus compatibility bindings; keep data semantics. |
| New Run / Quick Run | `/start`, existing Run setup components and `run-objective.js`/`run-roe-choice.js`/`run-form-terms.js` | contract preview, objective presets, draft, batch, model/environment APIs | Existing flow; compatibility scripts are E-only until native source is restored. |
| Live Run | `/runs/{id}/live`, `LiveRunPage-*`, Run monitor | orchestration, policy-trace, usage, control, contract | Existing route; data additions are bindings, not a second Live Run. |
| Overview | `/`, native `OverviewPage-*` | `/api/overview` and existing run/finding aggregates | Existing native overview; the removed Phase 3-3 replacement panel is not shipped. |
| Findings | `/findings`, native `FindingsPage-*`, analysis Findings tab | existing environment/run findings and finding-verification APIs | Existing native surface; normalized `/api/runs/{id}/findings` remains Backend-ready but is not rendered by a replacement Extension. |
| Evidence | `/analysis/{run_id}/evidence` tab in Run Analysis | existing evidence/gateway/integrity APIs; normalized links API remains available | No standalone Evidence route is created. |
| Report | `/analysis/{run_id}/report` and `/report/{id}` compatibility route | `/api/runs/{id}/report`, DOCX export | Existing analysis/report route; replacement report panel removed. |
| Retest | `/patches`, `PatchHistoryPage-*`, `PatchComparePage-*` | remediation, retest, verification APIs | Existing Retest surface; Finding ID validation is Backend-only and preserved. |

## Extension classification

The rollback removed only the Phase 3-3/3-4 replacement scripts: `findings-evidence-overview.js` and `report-retest.js`. They must not be recreated.

| Classification | Existing items | Decision |
|---|---|---|
| A. Real defect fix | `environment-list-cleanup`, `environment-terms`, `run-form-terms`, approval/pause labels, run naming | Keep where they correct existing labels, stale state, or a broken existing action. |
| B. Existing data binding | `run-finding-verification`, `findings-list-verification`, `overview-findings-count`, `run-orchestration`, `run-live-summary`, `run-live-overview`, `run-action-details` | Keep as compatibility bindings only; migrate into native components when source is restored. |
| C. Duplicate UI candidate | `kpi-trends`, `token-usage-trend`, `run-analysis-report-inline`, parts of chat/LLM/model helpers | Do not extend. Confirm native component ownership before any removal. |
| D. Replacement UI | Phase 3-3/3-4 normalized Findings/Evidence/Overview/Report/Retest panels | Removed in `0e5708c`; no replacement is shipped. |
| E. Temporary compatibility | RoE impact/choice, Run objective/contract preview, Live Run data panels, DOM lifecycle guards | Retain only because the native source is absent and the Backend contract already exists. Remove when the same binding is implemented in the recovered native component. |

An Extension is not removed solely because it is an Extension. The removal rule is duplicate or replacement behavior with a native equivalent; data-preserving compatibility behavior remains until source-based migration.

## Backend API duplication review

No identical route was found for the reviewed contracts. The meanings are intentionally different:

- `/api/runs/{id}/weaknesses` is candidate/review data; `/findings` is the normalized cross-source view.
- `/finding-verification` is verifier output; `/findings` labels it alongside Agent report, Console review, Shadow, Gateway, and evidence state.
- `/evidence` and Gateway artifact endpoints expose recorded evidence; `/evidence/links` exposes lineage references without raw request/response bodies.
- `/policy-trace` records action policy/Safe Proof; `/orchestration` records workers, intents, progress, and termination.
- `/usage` is one Run's measured token/cost ledger; `/api/overview` is the cross-Run aggregate and preserves unmeasured values.
- `/report` composes existing Run, Findings, Evidence, Usage, RoE, and coverage data; it is not a second finding store.
- `/api/remediations` and retest routes own remediation linkage. The migration and Run-scoped Finding ID validation are retained.

## Verification performed

- Replacement Extension files are absent from `index.html` and `frontend.sha256`.
- Existing frontend manifest test passes.
- Existing Console operations and Run contract tests pass after rollback.
- The existing operator-authenticated Environment/Asset route was exercised previously; no new route was introduced here.

## Not connected yet

The normalized Findings/Evidence contract is Backend-ready but cannot be safely bound into the native page without restoring the frontend source or receiving an approved native bundle change. The Console therefore leaves this as an explicit integration gap instead of adding a duplicate panel.
