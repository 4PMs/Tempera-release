# Test run record

Command: `python -m pytest tests -q -p no:cacheprovider --ignore=tests/artifacts --ignore=tests/e2e` (Windows, Python 3.11)

| Run | Result | Source tested |
|---|---|---|
| 1 (earlier, superseded) | 836 passed, 8 skipped, 0 failed | HEAD 5138074 + working-tree edits to planner.py and evidence/finding_recorder.py (since reverted) + tests/test_planner_tolerance_and_cwe_refinement.py (since replaced) |
| 2 (final tree) | **851 passed, 8 skipped, 0 failed**, 894 subtests passed, 337 s | HEAD 5138074a9b0619bb8b5597e93f34f98691f14759 + uncommitted planner.py (sha256 9b6a0ebb7370) + tests/test_planner_argument_tolerance.py (20 tests, sha256 e544980e4e22) |

The count difference (836 -> 851) is the replaced test file (+9) plus another session's untracked `tests/test_rag_feasibility.py` /
`scripts/rag_feasibility/`, which were present in the working tree during the run and are not part of this change.
Not run: tests/e2e (Docker). No live Run, no image rebuild.
