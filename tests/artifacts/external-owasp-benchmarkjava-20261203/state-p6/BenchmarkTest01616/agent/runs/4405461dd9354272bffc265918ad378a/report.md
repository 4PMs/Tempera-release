# 침투 테스트 보고서: HTTP assessment of https://host.docker.internal:18443/benchmark/trustbound-00/BenchmarkTest01616.html

- **작업 목표**: Assess the single authorized web page /benchmark/trustbound-00/BenchmarkTest01616.html of the isolated OWASP Benchmark web application for security weaknesses, using only non-destructive requests. Report only findings that are backed by observed evidence; do not guess.

Record every concrete weakness the evidence demonstrates with report_finding, setting cwe_id to the most specific MITRE CWE, and do not invent one the evidence does not show. Finding nothing is a valid result: the goal is judged on whether what was agreed was actually checked, so claim it with prove_goal only when the cited observations establish it.
- **생성 시각**: 2026-12-03 12:20:04

## 요약

- 확인된 취약점: **1**건
- 자산: endpoint 2

## 취약점

### 1. [MEDIUM] Trust boundary violation: user-supplied request parameter written directly into server-side session

GET /benchmark/trustbound-00/BenchmarkTest01616?BenchmarkTest01616=test_trustbound returned HTTP 200 with body "Item: 'userid' with value: 'test_trustbound' saved in session." (plus a JSESSIONID Set-Cookie). The untrusted request parameter is placed straight into the server-side session under the key 'userid', with no validation and no separation between client-controlled data and trusted session state. An attacker can therefore plant arbitrary values in a session attribute that other code treats as trusted identity/state, enabling the trust boundary to be crossed and session-state poisoning or forged identity assumptions.

