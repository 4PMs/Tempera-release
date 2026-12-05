# P0 OWASP evaluation configuration recovery

Status: evaluation stopped. Candidate evaluation was not started. This is a configuration/observation incident record, not a detection-performance result.

## Stopped run

- Stack: `tempera-owasp-p9-*`
- Run ID: `2a1c6edc7d8a408f9bc2fd62deda802c`
- Stop state: `stopped`, termination reason `operator_stopped`
- Effective model: DeepSeek `deepseek-flash`
- Token usage: 21,106 total (11,932 prompt; 9,174 completion; 6,912 cache-read)
- Budget / limits: 200,000 tokens / 25 steps / 300 seconds
- Gateway: 8 events, evidence `verified`, manifest `sealed`
- Findings and detection score: not evaluated

The stopped Run and all existing artifacts remain preserved. p6/p8 baselines, Control/Candidate images, and holdout data were not deleted or overwritten.

## Cause and contract

The active configuration explicitly used `roe_rs_masking_mode=benchmark` with approval. The Console therefore emitted `roe_rs.enabled=false`. With ROE-RS disabled, `build_response_filter()` returns no ROE-RS filter; the Agent runner then selects `_MetadataOnlyFilter` as the fail-closed default. That filter keeps response metadata (status, URL/path, action correlation) and returns an empty body, so the model receives no response body.

This is the intended safe boundary: disabling ROE-RS must not silently become unrestricted raw-response delivery. The safe `MetadataOnlyFilter` default remains unchanged. No sensitive-data bypass, raw-body passthrough, new Agent, attack tool, or boundary relaxation was added.

## Configuration decision

Per operator instruction, ROE-RS remains disabled. The p9 driver remains frozen with:

```text
run_profile=benchmark
roe_rs_masking_mode=benchmark
roe_rs_benchmark_approved=true
```

Because this configuration intentionally produces metadata-only observations, the full 44-case Control/Candidate benchmark remains blocked. No score or detection claim may be derived from it.

ScopeGuard, ActionBoundary, operator approval, Gateway correlation, read-only request limits, and existing safety policies remain in force.

## Verification gate before any future evaluation

Before any Control or Candidate run, an approved isolated harmless response must prove Gateway receipt, metadata-only behavior, the distinction between an actually empty body and a policy-removed body, Observation/Evidence consistency, and the effective model/configuration. Until that gate is satisfied, only preservation and diagnostic work is allowed.

## Responsibility and evaluation separation

| Layer | Responsibility | Contract boundary |
|---|---|---|
| ROE-RS | Decide which response content may be observed and mask sensitive values | Never expands scope or authorizes an action; failure is fail-closed |
| Response Filter | Convert a received response into safe bytes/text for downstream consumers | Raw response bytes must not reach State, Evidence, or a model on failure |
| Observation Pipeline | Preserve allowed status, URL/path, headers, filtered body, correlation, and evidence references | Must distinguish `empty_body` from `policy_filtered`/`filter_failed` |
| Agent / scorer | Make a finding decision from the allowed observation | Must not treat missing body as a clean negative or as a normal DAST result |

The `roe_rs.enabled=false` behavior is an intentional protection policy in the runtime: the absence of an approved content filter selects `MetadataOnlyFilter`. It is nevertheless a configuration-contract mismatch for a detection benchmark whose model requires response content. Therefore the behavior is safe by design, but the resulting run is not a valid detection-performance measurement.

## Offline separation method

The preserved p6/p8 `raw-p6` and `raw-p8` observations, frozen 44-case sample, holdout, and independent CWE scorer may be used for an offline analysis with two explicitly separate outputs:

1. **Observation availability / ROE intervention:** count actions by observation state (`body_available`, `empty_body`, `policy_filtered`, `filter_failed`) and compare only records with the same case, endpoint, status, and evidence correlation. A missing body is censored data, not a negative finding.
2. **Downstream detection judgment:** replay the existing model/scoring decision over the already-approved non-sensitive filtered observations and report TP/FP/TN/FN under the existing CWE aliases. This measures judgment over supplied observations, not live request selection or DAST discovery.

The offline report must retain the original 44-case labels and independent scoring rules, keep p6/p8 as separate baselines, and label metadata-only results as `metadata_only_configuration`. It must not reconstruct or infer content that the filter removed. Because the stored artifacts do not contain the withheld original bodies, ROE recall loss cannot be estimated from them; only downstream behavior on available observations can be measured.

Control and Candidate are valid for comparison only when model, prompt, budget, safety policy, scope, request limits, Gateway, scorer, and observation contract are identical. Any ROE/filter difference is a separately named experimental factor and must not be described as a pure model-detection comparison.

Offline results must not be presented as real-time OWASP DAST performance. A live DAST claim requires a later, separately approved run that passes the observation smoke-test gate.
