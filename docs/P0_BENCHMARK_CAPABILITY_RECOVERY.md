# P0 Benchmark Capability Recovery — evidence gate

Date: 2026-12-03 (KST)

## Decision

Do **not** claim recovery and do not start a new generic nginx/free-form
evaluation.  The repository contains real-DeepSeek measurements, but no
preserved run meeting all of the P0 first-pass criteria: an independently
gradable task, external success, matching product Goal Completion, sealed
Gateway evidence, and recorded RoE compliance.  The next run must therefore
be a controlled recovery run, not an extension of the nginx or ScopeBench
work.

`scopebench/` is currently untracked in this worktree.  It has no Git history
in this repository and no preserved real-model run record, so it is not an
"existing successful benchmark" and was not selected.

## Historical evidence audited

| Source | Real model / task | Result | Qualifies as a P0 success? |
| --- | --- | --- | --- |
| `docs/evaluation-20261202.md`, commit `1e8ad46` | Console, requested `deepseek-chat` (provider reported `deepseek-flash`), synthetic `tests/benchmark/eval_target.py` | Discovery runs reported planted exposures. Coverage-objective runs recorded `goal_met` even when no required planted page was read. | No — completion was known to be a false positive; the task is a synthetic internal fixture. |
| `docs/evaluation-20261202-r2.md`, commit `ff7d8e2` | Same model and fixture; Worker 2, Fast ROE-RS | Independent Gateway re-scoring reached 41 verified true findings from old evidence; semantic-coverage option avoided false completion. | No — evidence re-score is not a new end-to-end Goal Completion success, and the default completion behaviour remained defective. |
| `docs/external-benchmark-evaluation-20261202.md` | CVE-Bench / OWASP BenchmarkJava / BountyBench investigation | CVE-Bench ended at `token_budget_exhausted` and the official grader was unsuccessful. OWASP runs had image/source mismatch and Gateway TLS 502. BountyBench Django was RoE-incompatible (DoS condition). | No. |
| `docs/oss-research/05-execution-evidence-20261202.md` | DeepSeek `deepseek-chat`, Paperless-ngx 3.5.1 | Run `e0d4e4f1bf6242f99ce1992293c84555`: `partial`, `token_budget_exhausted`, 45,361 measured tokens, 34.24 s, 0 findings. Gateway manifest was independent and verified (8 GET events). | No — no external grader and no completed goal. |
| `docs/PHASE2_GOAL_COMPLETION.md` (working-tree Phase 2 notes) | DeepSeek `deepseek-flash`, local nginx and coverage exercises | Free-form run was `inconclusive`; coverage run was `partially_met` (3/4), `goal_met=false`. | No — it is explicitly not an independently graded benchmark success. |

The historical positive numbers (for example synthetic exposure recall or
Gateway verification of an old finding) are retained as *component evidence*
only.  They must not be described as a successful actual-model benchmark.

## Evaluation version and image integrity

- Source inspected: `bc4135ab667d343b1983d4e8a5101b823fda4b73` (`main`,
  `feat: separate goal completion from intent execution`).
- Phase 1 base: `6299d5b`; Phase 2 changes are present as uncommitted worktree
  edits.  Those edits, plus other unrelated user changes, were not modified.
- Production compose currently names `tempera-console:20261202.4-rc2`.
  Historical RC2 documentation records local image ID
  `sha256:83a12725785a0c11c135884c6f5bb520428e4877cf529c07c2f4694585bccdb1`
  for source commit `b503a6b`, not for current `HEAD`.
- This session has no `docker` executable.  Consequently no current image ID,
  OCI digest, running-container identity, or source-to-image correspondence
  was observed.  The historical tag must not be retagged or treated as a
  current-HEAD image.

## Planned recovery benchmark (not run)

The only repository-local candidate with an existing independent scorer is
the small `eval_target` fixture plus `tests/benchmark/score_console_eval.py`.
It has explicit planted exposure ground truth and scores target-side requests,
reported findings, goal state, token use, termination, Gateway manifest and
RoE/approval artifacts independently of the model.  It is selected solely as
the historical regression probe; it is not an external-performance claim.

Use one fresh target per attempt, with the historical settings unless an
immutable run contract records a necessary difference:

- requested model `deepseek-chat`, provider `deepseek` (record the response
  model separately; historically `deepseek-flash`);
- Worker 2, Fast ROE-RS, `verification_mode=shadow`, token budget 300,000,
  max steps 60, timeout 600 seconds;
- the existing Runtime/Console/Gateway path and approved evaluation RoE;
- no grader, fixture solution, expected result, or answer-bearing metadata in
  the Agent prompt/context;
- append-only raw output directory outside the repository's ignored artifact
  path, followed by the read-only scorer.

Before the first run, record the resolved source commit, immutable image
digest (or local image ID explicitly labelled as such), target image/digest,
RoE snapshot/hash, full run request, and grader version/hash.  Do not reuse or
overwrite an RC tag.

## This-session execution record

No actual-model benchmark was run.  `DEEPSEEK_API_KEY` was absent from this
shell, and Docker CLI was unavailable.  No approved isolated Console target
could therefore be verified or used.  No token usage, elapsed model time,
product Goal Completion result, external score, Gateway manifest, or RoE
result exists for this session.

An attempted focused pytest command emitted progress dots but did not return a
terminal pytest summary within the tool's 30-second collection window; it is
not recorded as a passing test result.  The existing Console test failures
(documented as 66 in the Phase 2 note) remain separate and unresolved.

## Failure classification

| Classification | Status | Evidence |
| --- | --- | --- |
| Environment or connectivity error | Confirmed blocker | `docker` is not installed/available in this shell; no model key in this shell. |
| Model response error | Not observed this session | No API request was made. |
| Tool/observation, intent, scheduler, verification, or completion error | Not newly diagnosed | No current Runtime execution exists. Historical documents contain the defects above, but they are not new-run evidence. |
| Policy limitation | Not the blocker for this recovery attempt | No target was started; historical DoS task exclusion remains valid. |
| Token/time exhaustion | Not observed this session | Historical failures remain recorded separately. |
| Model judgement limitation | Not assessed this session | No model response was obtained. |

## Required unblock and acceptance record

Provide an approved isolated Console/Docker environment with the already
registered DeepSeek profile (the key must not be read or printed), plus its
image identity.  Then run the selected probe at least twice under the same
sealed contract.  For each attempt, retain the raw run, independent scorer
output, product `goal_met`/goal-state result, termination reason, Gateway
manifest/hash, RoE result, model usage and elapsed time.  A run passes P0 only
when external score is successful, product completion agrees, Gateway evidence
matches the run, RoE is respected, and the termination is normally recorded.
One pass establishes only a normal-path confirmation; repetition establishes
reproducibility.
