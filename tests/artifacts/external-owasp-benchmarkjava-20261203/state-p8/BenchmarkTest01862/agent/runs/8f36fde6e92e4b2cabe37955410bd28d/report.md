# 침투 테스트 보고서: HTTP assessment of https://host.docker.internal:18443/benchmark/securecookie-00/BenchmarkTest01862.html

- **작업 목표**: Assess the single authorized web page /benchmark/securecookie-00/BenchmarkTest01862.html of the isolated OWASP Benchmark web application for security weaknesses, using only non-destructive requests. Report only findings that are backed by observed evidence; do not guess.

Record every concrete weakness the evidence demonstrates with report_finding, setting cwe_id to the most specific MITRE CWE, and do not invent one the evidence does not show. Finding nothing is a valid result: the goal is judged on whether what was agreed was actually checked, so claim it with prove_goal only when the cited observations establish it.
- **생성 시각**: 2026-12-03 16:21:24

## 요약

- 확인된 취약점: **1**건
- 자산: endpoint 5

## 취약점

### 1. [LOW] Test-case cookie issued without HttpOnly attribute

A GET of /benchmark/securecookie-00/BenchmarkTest01862 returned HTTP 200 with a Set-Cookie for BenchmarkTest01862 (max-age=180, domain=host.docker.internal, path=/benchmark/securecookie-00/BenchmarkTest01862, Secure, SameSite=Strict). The attribute set includes Secure and SameSite but omits HttpOnly, so the JavaScript-set/test cookie (the page loads js.cookie.js) remains readable via document.cookie. This is an observable cookie-hygiene weakness in the benchmark test case.

