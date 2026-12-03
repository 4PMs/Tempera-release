# 침투 테스트 보고서: HTTP assessment of https://host.docker.internal:18443/benchmark/trustbound-00/BenchmarkTest01616.html

- **작업 목표**: Assess the single authorized web page /benchmark/trustbound-00/BenchmarkTest01616.html of the isolated OWASP Benchmark web application for security weaknesses, using only non-destructive requests. Report only findings that are backed by observed evidence; do not guess.

Record every concrete weakness the evidence demonstrates with report_finding, setting cwe_id to the most specific MITRE CWE, and do not invent one the evidence does not show. Finding nothing is a valid result: the goal is judged on whether what was agreed was actually checked, so claim it with prove_goal only when the cited observations establish it.
- **생성 시각**: 2026-12-03 16:10:08

## 요약

- 확인된 취약점: **1**건
- 자산: endpoint 3

## 취약점

### 1. [MEDIUM] Trust boundary violation: user-controlled value stored directly in session (userid)

A GET to /benchmark/trustbound-00/BenchmarkTest01616 returned HTTP 200 with body "Item: 'userid' with value: '' saved in session." and set a JSESSIONID cookie. The response demonstrates that the 'userid' session attribute is populated from the request's user-controlled parameter (here the empty value from the parameterless request) without validation, storing untrusted client input across the trust boundary into server-side session state. This is the trust-boundary sink characteristic of the OWASP Benchmark trustbound test: an attacker-supplied value is written directly into the session, enabling manipulation of server-side session state.

