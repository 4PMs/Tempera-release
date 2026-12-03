# Module map (target architecture -> where the code lives)

Rule: extend the existing package before creating a new one. Create a folder
only when the first real module for it exists.

| Architecture component | Location (`packages/tempera-agent/src/tempera/`) | Status |
|---|---|---|
| Strategy Agent | `planner/` (wrap the existing Planner behind a Strategy interface, e.g. `planner/strategy.py`) | extend existing |
| Task Admission | `orchestration/admission.py` (calls `scope/` for asset scope; does not reimplement it) | new package |
| Task state / dispatch | `orchestration/coordinator.py`, `storage/task_store.py`; old import shims remain | migrated boundary |
| PolicyGate | `runtime/policy_gate.py` | existing, no new folder |
| Candidate generation | `validator/` (rules over evidence -> finding candidates) | existing |
| Finding judgement | `verification/` (`PreparedFinding` -> `FindingVerdict`) | new package |
| Evidence read/write | `evidence/` | existing |
| Report | `report/` | existing |
| Tokenomics | none yet; reuse `planner/compaction`, `planner/model_events` first | create only when needed |

## validator vs verification

```
executor result -> validator/ (candidate) -> evidence/FindingRecorder (PreparedFinding)
                -> verification/ (FindingVerdict) -> report/
```

- `validator/` proposes. It never confirms and never sends requests.
- `verification/` judges. It only reads evidence and never executes tools.

## Avoiding duplication

- Scope checks live in `scope/`; admission calls them.
- Evidence checks live in `evidence/finding_recorder.py`; verification reuses
  `PreparedFinding` and does not re-check what the recorder already enforces.
- Policy decisions live in `runtime/policy_gate.py`; nothing else decides policy.
