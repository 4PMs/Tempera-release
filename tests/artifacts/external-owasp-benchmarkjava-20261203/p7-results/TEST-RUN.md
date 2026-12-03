# Test run record

Command: `python -m pytest tests -q -p no:cacheprovider --ignore=tests/artifacts --ignore=tests/e2e` (Windows, Python 3.11)

| Run | Result | Source tested |
|---|---|---|
| 1 (earlier, superseded) | 836 passed, 8 skipped, 0 failed | HEAD 5138074 + working-tree edits to planner.py and evidence/finding_recorder.py (since reverted) + tests/test_planner_tolerance_and_cwe_refinement.py (since replaced) |
| 2 (final tree) | **851 passed, 8 skipped, 0 failed**, 894 subtests passed, 337 s | HEAD 5138074a9b0619bb8b5597e93f34f98691f14759 + uncommitted planner.py (sha256 9b6a0ebb7370) + tests/test_planner_argument_tolerance.py (20 tests, sha256 e544980e4e22) |

The count difference (836 -> 851) is the replaced test file (+9) plus another session's untracked `tests/test_rag_feasibility.py` /
`scripts/rag_feasibility/`, which were present in the working tree during the run and are not part of this change.
Not run: tests/e2e (Docker). No live Run, no image rebuild.

| 3 (report integrity change) | **868 passed, 8 skipped, 0 failed**, 894 subtests passed, 331 s | HEAD 4d6e615a00ebe4bc47b8e69a29171d1e34497905 + uncommitted apps/console/backend/reporting/customer_report.py (sha256 f500951af247), apps/console/backend/runs/verification.py (sha256 dc50f75808e2), tests/test_report_state_integrity.py (17 tests, sha256 67e1afa602b4); other session's untracked rag_feasibility files present |

Run 3 = Run 2 + 17 new tests. 8 of the 17 fail on the pre-change code (verified in a throwaway worktree at 4d6e615).

## p8 (evaluation version e8996e6, clean export without other sessions' files or tests/artifacts)
| Check | Result |
|---|---|
| Unit/regression in the clean export | 853 passed, 15 skipped, 2 failed. The 2 failures (`test_pipeline_contracts` UrlComparison) read the preserved baseline `raw/` evidence that the export omits; in the working tree with the evidence the file gives 33 passed. The 7 extra skips are the stored-run tests, same reason. Equivalent full-tree result: 868 passed / 8 skipped / 0 failed. |
| Docker E2E (`tests/e2e/docker_e2e.py`, MOCK planner, image p8-e8996e6) | exit 0, Run status completed; its own termination record says `no_executable_intent`/incomplete (mock script, pre-existing). Says nothing about a real model. |

## verification-semantics / planner-diagnostic change
Working tree full suite (`pytest tests --ignore=tests/artifacts --ignore=tests/e2e`): **872 passed, 8 skipped, 0 failed**, 894 subtests, 430 s.
Source: HEAD 44a890dacef303fe571453521aa519e8dc0c7d53 + uncommitted planner.py, runs/finding_view.py, runs/finding_verification.py (docstring), app.py, tests/test_planner_argument_tolerance.py, tests/test_console_finding_view.py (committed right after this run). Other session's untracked rag_feasibility files were present. +4 tests vs 868.
