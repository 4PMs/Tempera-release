# P8 회귀 원인 분석 (p6 4eb4d26 vs p8 e8996e6, 88개 Run 기록, 읽기 전용)

제품 코드·채점·기준선·다른 세션 파일은 변경하지 않았다. 재실행 없음. 스크립트: `tokens.py`, `variance.py`, `obs.py`, `verification_layers.py` (같은 폴더, 출력 json 포함).
구분: **[관측]** 저장 기록에서 직접 센 값, **[확인]** 코드·기록으로 인과까지 확인, **[추정]** 가설, **[미확정]** 구분 불가.

## 0. 먼저 정정할 것 (이전 보고의 오류)

이전 보고와 지시문의 "독립 검증 0건 / Gateway-verified-only 0"은 **채점 스크립트의 `verified` 계층이 Run 도중(in-run) 판정만 읽기 때문에 나온 값**이다 (`analysis.py:31-32`, `ver(f)`는 `finding-verification.json`의 최상위 `findings[].verdict`).
같은 파일의 `post_run`(Gateway 봉인 후 재검증) 블록에는 **p6 12건 전부, p8 17건 중 14건이 `verified`**로 기록되어 있다(§3). 즉 "0건"은 틀린 표현이고, 반대로 "verified = 취약점 입증"도 아니다(§3). 이 정정에 따라 어떤 Finding도 승격하지 않았고 점수도 바꾸지 않았다.

## 1. 성능 하락의 원인 구분

| 항목 | 내용 |
|---|---|
| 관측 | Recall 22.7→13.6%, FPR 4.5→22.7%, OWASP 점수 18.2→−9.1 (TP 5→3, FP 1→5). 3개 Run(p5 34케이스, p6, p8) 비교: 케이스 34개 중 13개가 세 Run 사이에서 결과가 달라짐(양방향). 같은 34케이스 기준 p5/p6/p8 Recall 26.3/26.3/15.8%, FPR 13.3/6.7/26.7%. |
| 관측: Run 간 일치도 | 결과 일치: p5-p6 27/34, p6-p8 36/44(82%), p5-p8 22/34. **요청 집합이 완전히 같은 케이스: p5-p6 1/34, p5-p8 0/34, p6-p8 3/44** (요청 URL 평균 Jaccard 0.32). 종료 사유가 같은 케이스: 14/34, 10/34, 18/44. |
| 관측: 통계 | FPR 1/22 vs 5/22 Fisher p=0.185, Recall 5/22 vs 3/22 p=0.70. 케이스별 토큰 SD ≈ 56k(평균의 약 75%). |
| 확인 | p6→p8 사이 제품 동작 코드 차이는 Planner 인자 허용(2c2d9c2)뿐이고, 411e3f5는 Report/검증 뷰만 바꾼다(탐지 경로 아님). 두 Run 사이 탐색 경로가 매번 크게 달라지는 것은 p5→p6(코드 다름)에서도 같다. |
| 추정 | Planner 거부 감소로 이전에는 버려지던 제안이 실행되어 탐색 경로가 달라졌을 수 있다(§5). 검증된 바 없음. |
| 확인되지 않은 것 | 하락이 모델 변동인지 Planner 변경 영향인지 **미확정**. 케이스당 1회라 분리 불가. p6→p8 일치율(82%)이 p5→p6(79%)보다 낮지 않다. |
| 수정 필요 | 코드 수정 없음. 구분하려면 같은 이미지로 반복 실행이 필요하나 지시에 따라 보류. |

## 2. 뒤바뀐 8개 케이스 (p6 → p8)

| 케이스 | 결과 | 동일 증적? | 관측·판단 |
|---|---|---|---|
| 00679 sqli | TP→FN | **같음** (두 Run 모두 `No results returned for query: SELECT TOP 1 ...` 응답) | p6 CWE-89 high, p8 CWE-209 low. **같은 증적에 다른 CWE** [관측] |
| 00175 cmdi(안전) | TN→FP | **같음** (같은 페이지 2건) | p6 무보고, p8 CWE-78 high. **같은 증적에 다른 판단** [관측] |
| 00724 xss | TP→FN | 거의 같음 (p6 `reflectionprobeA`, p8 `probeABC123`, 둘 다 값이 그대로 반사) | p8은 반사를 관측했으나 Finding 없음. p8 Run은 `partial_complete`, 실행 오류 6·중복 거부 6, report_finding 시도 기록 없음. 이유 [미확정] |
| 01433 weakrand | TP→FN | **다름** (p8은 URL 1개만 요청, 쿠키 값을 돌려주는 핸들러 URL을 요청하지 않음) | 증적 수집 차이 [관측] |
| 01315 sqli(안전) | TN→FP | 다름 (p8만 `foo=` 등 추가 프로브) | 에코된 쿼리 문자열을 인젝션으로 해석 [관측] |
| 02376, 02384 ldapi(안전) | TN→FP | 다름 (p8 추가 프로브 2~4개) | 에코된 LDAP 쿼리 문자열을 인젝션으로 해석 [관측] |
| 02710 securecookie | FN→TP | 다름 (p8만 마커를 담은 프로브로 `secure flag set to: false` 응답 확보) | 더 나은 탐색 [관측] |

요약 [관측]: 3건은 같은 증적에 다른 판단, 4건은 다른 증적(탐색 차이), 1건은 이유 미확정. "증적이 같은데 판단이 다르다"가 확인된 두 건은 모델 판단 변동의 직접 증거다.

## 3. 독립 검증이 모두 Inconclusive인 이유와 "verified"의 의미

| 항목 | 내용 |
|---|---|
| 관측 | in-run 판정: p6 12건 전부 inconclusive, p8 16 inconclusive + 1 refuted. 사유는 항상 `evidence_provenance=agent_only`, `evidence_correlation=unsupported`, "independent Gateway provenance and endpoint correlation are unavailable". Gateway 무결성은 44/44 정상(manifest verified, 불일치 0, closure `ok`). |
| 확인 | in-run 검증은 로컬 Agent 내보내기를 읽으며 이것은 항상 `AGENT_ONLY`다(`verification/reader.py:57,68`, `verifier.py:163-173`). Gateway 봉인은 Run 종료 후에 일어나므로 in-run 판정은 구조적으로 inconclusive가 된다 [봉인 시점 때문이라는 부분은 설계 문서 기반 추정]. 봉인 후 `post_run` 단계가 같은 Finding을 Gateway 트래픽으로 다시 판정한다(`runs/finding_verification.py:80-126`). 이 파일의 주석: "A verdict here is still shadow and still not a confirmation." |
| 관측: post-run 판정 | p6 verified 12/12, p8 verified 14, refuted 1(01315 CWE-89), inconclusive 2. 전부 `independent_confirmed` + `matched`, 수준은 `traffic_backed`, `exploitability`·`potential_impact`는 `unknown`. |
| 확인: 의미 | `verified`는 에이전트가 인용한 문자열/상태(`http_body_contains`, `http_status`)가 **Gateway가 독립 기록한 응답에 실제로 있다**는 뜻이다. CWE 분류나 취약점 존재를 입증하지 않는다. 실제로 verified 판정 중 **p6 7/12, p8 11/14는 정답과 다른 CWE이거나 안전 케이스의 Finding**이다(`verification-layers.json`). |
| 추가 관측 | Console Findings 목록의 `summarize`는 `read(root)["unique_findings"]`, 즉 in-run 계층을 센다(`runs/finding_verification.py: summarize`). 따라서 화면의 "독립 검증" 열도 post-run verified를 반영하지 않는다. |
| AI 자동 수락 | 독립 검증으로 집계되지 않는다 (`counts_as_confirmed` 전부 false 확인). 두 계층 어디에도 `ai-auto`가 들어가지 않는다. |
| 수정 필요 | **표기 문제**: 두 계층의 이름과 "verified가 증명하는 것"이 화면·채점·보고서에서 구분되지 않음. 코드 변경은 하지 않았고 변경 시 별도 승인 필요. |
| 확인되지 않은 것 | in-run 계층이 Gateway 증적을 읽도록 바꿀 수 있는지(설계상 가능 여부), 채점 `verified` 계층에 post-run을 포함해야 하는지는 채점 기준 변경이라 다루지 않음. |

## 4. Finding 근거 충분성·CWE 일관성

| 항목 | 관측 | 원인/코드 | 수정 필요 | 미확정 |
|---|---|---|---|---|
| 새 오탐 4건 | 에코된 문자열(쿼리·명령 출력 문구)을 근거로 high 심각도 보고. 검증 클레임은 `http_body_contains` 마커 존재 여부뿐 | 클레임 규칙은 문자열 존재만 확인(`verification/claims.py`, `verifier.py`의 rule). 안전/취약 변형이 같은 문구를 출력하는 Benchmark 구조상 GET만으로 구분 불가 [추정] | 구분 근거 없음. 코드 수정 보류 | 모델이 달라지면 줄어드는지 [오프라인에서는 sonnet/haiku가 FP 0, p7] |
| CWE 불일치 | 같은 증적에 CWE-89 vs CWE-209(00679), 01486 crypto에 CWE-319/311(정답 327) | CWE는 모델 자유 선택. 기록기는 형식만 검사(`planner.py:_finding_cwe`), 변경 없이 저장 | 아니오(상위 CWE 재분류는 근거 부족 사례를 키워 철회함, p7) | 같은 증적에서 변동이 얼마나 잦은지(반복 필요) |
| 위험 심각도 | 안전 케이스에 high 3건(00175, 01315, 02376) | 위와 동일 | — | — |

## 5. Planner 인자 오류·재시도·중복·토큰

| 항목 | 관측 | 확인된 원인/코드 | 수정 필요 | 미확정 |
|---|---|---|---|---|
| 거부된 도구 호출 | 78 → 25. `purpose` 계열 62 → 0 | 2c2d9c2 (`planner.py` `_require_tool_fields`/purpose). 리플레이와 실측 일치 | 아니오 | 남은 25건 중 10건은 `field_errors`가 저장되지 않아 이유 불명(method=GET 인데 거부), 5건 method, 6건 `depends_on`, 나머지 소수. 거부 사유 미저장은 `planner.py:435` 부근 진단 공백 |
| 토큰 | 3,596,731 → 3,836,197 (+239k, +6.7%). Planner 호출 537→529(−8), 입력 3.14M→3.36M(+218k), 출력 242k→238k, 검증 입력 188k→209k, 검증 호출 217→253, 캐시 읽기 1.82M→1.80M | **입력 토큰 증가가 전부**. Planner 호출당 입력 5,844→6,345(+8.6%)가 그래프 안 Intent 수와 함께 커짐(Run별 상관 r=0.83 p6, 0.89 p8; 적합 3814+166n vs 3695+190n). Run당 Intent 9.5→11.0 | 아니오 | 거부 호출 감소가 Intent 증가를 낳았는지는 추정 |
| 분해 | 토큰 한도 소진이 p8에서 6건(p6 4건): 이 6건이 +460k, 나머지 38건은 −221k. 케이스별 증감 ±100~177k가 양방향 | 한 Run의 분산이 합계 변화보다 크다. Run당 토큰 중앙값 70.7k→77.5k, Mann-Whitney p=0.65 | 아니오 | +6.7%는 통계적으로 구분되지 않음 |
| 중복 작업 | Intent 416→483, 완료 186→217, **중복 거부 92→127(+35)**, semantic 미충족 44→52 | 이미 끝난 읽기를 다시 제안하면 막지 않고 스케줄러가 실행 단계에서 `duplicate_action`으로 거부(`planner.py:_drop_work_already_queued` 주석, `restraint_engine.py`, `worker_dispatch.py:173`) | **후보**: 완료된 동일 읽기를 계획 단계에서 거르고 사유를 피드백하는 변경. 라이브 A/B 필요, 지금은 보류 | 피드백 경로가 바뀔 때의 영향 |
| 종료 사유 | 케이스 44개 중 26개가 다른 종료 사유로 바뀜(양방향). no_executable_intent는 14→14, goal_completed 24→20, token_budget 4→6, partial_complete 2→4 | 동일 코드 경로에서의 변동 [관측] | 아니오 | — |
| 실행 오류 | 36(p8) / 49(p6), 거의 전부 `username`/`password` 쿼리 키 거부 | 민감 쿼리 키 규칙(안전 경계, 변경 금지) | 아니오 | — |

## 6. Goal 완료 주장과 실제 관측

| 관측 | 내용 |
|---|---|
| goal_completed | p6 24 → p8 20. 이 중 정답이 취약인데 못 찾은 Run: p6 10, p8 6 |
| 쿼리가 붙은 요청이 한 번도 없는데 goal_completed | p6 3(00679, 00175, 01030), p8 4(00679, 00372, 00175, 01616). 이 중 취약인데 놓친 것: p8 00679, 00372 |
| 확인 | 목표는 "coverage 항목(input handling, error behavior)을 충족"으로 닫힌다(`agents/verification/agent.py:_judge_coverage`). `met`는 "취약점이 없다"는 결론이 아니다. 실제로 쿼리 없이 핸들러를 기본값으로 호출해 SQL 오류 문구를 얻는 경우(00679)도 있어 "쿼리 없음=입력 미시험"으로 단정할 수 없다 |
| 확인되지 않은 것 | 개별 coverage judge 판단의 정확도. 이는 phase4 기준선의 "judge 거짓 인정 1/5"와 같은 계통이나 이번 기록만으로는 측정하지 않음 |

## 7. 종합

| 질문 | 결론 |
|---|---|
| 성능 하락은 모델 변동인가 | 변동 규모(요청 집합 동일 0~3건, 결과 일치 79~82%)가 하락과 같은 크기라 **미확정**. 변동으로 설명 가능하나 제품 영향 배제 불가 |
| 제품 변경 때문인가 | 인과 증거 없음. 두 Run 간 동작 코드 차이는 Planner 인자 허용 하나 |
| 관측·검증 한계인가 | 일부 확인: 같은 증적에서 판단이 갈리고(2건), 안전/취약 변형이 같은 문구를 내는 구조와 GET/HEAD 한계로 FP를 걸러낼 신호가 없다. verified가 취약점을 입증하지 않는다(§3) |
| 토큰 +6.7% | 입력 토큰(Intent 수에 비례) 증가. 통계적으로 구분 불가 |

**수정이 필요한 것으로 확인된 것**: 검증 계층·의미의 표기 구분(§3), 거부 사유 미저장(§5). 둘 다 이번에 변경하지 않았다.
**추가 개발은 시작하지 않았다.** 원인 분리에는 동일 이미지 반복 실행(케이스당 N≥3)이 필요하며 지시에 따라 보류.

## 정오표 (후속 작업에서 확인)
- §5 "Planner 거부 25건 중 10건은 이유가 저장되지 않았다"는 **틀렸다**. 그 10건은 `refused-*.json`이며 `reason`이 저장되어 있다(범위 밖/잘못된 URL 거부). 사유가 전혀 없는 것은 JSON이 아닌 인자 1건뿐이다. 자세한 내용은 `../semantics/README.md`.
