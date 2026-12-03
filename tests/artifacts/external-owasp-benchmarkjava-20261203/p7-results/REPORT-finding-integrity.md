# Finding / report integrity: the five Runs with an empty report document

Read-only on `raw-p6/` and `state-p6/`. Commits 2c2d9c2 and 4d6e615 are unchanged. Detection figures are unchanged (22.7% measured baseline).

## 1. Why 00618, 00679, 01030, 02037, 02086 show no finding in `report.json`

The internal finding is **not lost**. All five are in `summary.assessment.findings` (Agent Reported). The report document is seeded only
from weaknesses whose state is `confirmed` (`reporting/report.py: seed`), and a weakness is `confirmed` only when the Run is accepted
**and** the individual CWE review (an AI judge, `runs/aitl_review.py`) accepted it (`security/findings.py: run_weaknesses`).

| Run | CWE | Stored CWE review | Weakness state | Why it is absent from the report document |
|---|---|---|---|---|
| 00618 | CWE-200 | rejected by AI ("own input reflected; 'sensitive' is self-asserted") | rejected | rejected review |
| 00679 | CWE-89 | none recorded (AI judge uncertain, or its call failed) | candidate | no CWE acceptance |
| 01030 | CWE-22 | none recorded | candidate | no CWE acceptance |
| 02037 | CWE-943 | none recorded | candidate | no CWE acceptance |
| 02086 | CWE-693 | accepted by AI | unmeasured | Run status `partial` (no_executable_intent) forces `unmeasured` |

The other six findings (00724, 01185, 01433, 01616, 01748, 02113) have an accepted CWE review and appear as `proof.state=confirmed`.
So "confirmed" in the report document means *AI-accepted*, not human-accepted and not independently verified (all 11 verdicts are inconclusive).

## 2. Real defects found by replaying the stored payloads through the existing builders

| # | Defect | Evidence | Fix |
|---|---|---|---|
| 1 | Customer report showed an AI-rejected CWE as "evidence unconfirmed", hiding the rejection | 00618 | rejected review is stated with its reason; stays open for a person |
| 2 | AI-accepted weakness shown as "검토 승인 확인" without saying it is automatic | 6 accepted findings, all `reviewed_by=ai-auto` | note now says "AI 자동 검토 수락 (사람의 승인 및 독립 검증 아님)"; state value and counters unchanged |
| 3 | An accepted review on a partial/unaccepted Run read as "no review record" | 02086 | note says the acceptance was not turned into a confirmation |
| 4 | A saved report listed each seeded finding twice (doc row + agent row, both "검토 중") because the agent finding has no id and no asset list | 00724, 01185, 01433, 01616, 01748, 02113 | same CWE + same title + same evidence refs + no assets pairs them (still only a unique match within the Run) |
| 5 | Remediation verification read `goal_success` of a finished assessment **without a finding** as "weakness reached" | 14 Runs `goal_completed` with no assessment | assessment-profile Run without a conclusion: baseline not reached, retest "no outcome"; a retest with no finding is stated as not evidence of a fix |

Replay of the 11 stored findings through `customer_report.build`: rows per finding 2 -> 1 for the six paired ones, 1 -> 1 for the rest; no row is `확인 완료`
(the single-Run export passes no sealed evidence, so no per-finding fact is available; that conservative behaviour was left as is).

## 3. State vocabulary as the existing data contract carries it

| Requested state | Field today |
|---|---|
| Agent Reported | `summary.assessment.findings[]` |
| AI Accepted | `assessment.review_status=accepted` + `reviewed_by=ai-auto`; weakness review `reviewed_by=ai-auto`; stored weakness state `confirmed` |
| Human Accepted | same fields with a person in `reviewed_by` (none in the 44 Runs) |
| Independently Verified | post-run verdict `verified` / `counts_as_confirmed` (0 of 11) |
| Inconclusive | verdict `inconclusive` (11 of 11); weakness state `candidate`/`unmeasured` |
| Assessment Completed | `termination_reason=goal_completed`, `goal_success` (execution state only) |
| No Finding Reported | `assessment` absent (14 completed Runs); this is **not** a statement that the target is safe |

Not changed: approval policy, ai-auto acceptance itself, the `ASSESSMENT` wording, the console frontend, the persisted data shape.
Not fixed: `report.json` derived key `not_reached` also lists candidate/rejected/unmeasured weaknesses (renaming it is an API change).

## 4. Verification of the fix
`tests/test_report_state_integrity.py` (17 tests): 8 fail on the pre-change code (checked in a throwaway worktree at 4d6e615) and pass now; they include
replays of the stored 00618/00679/01030/02037/02086/00724/01616 payloads. Full suite: see `TEST-RUN.md`.
