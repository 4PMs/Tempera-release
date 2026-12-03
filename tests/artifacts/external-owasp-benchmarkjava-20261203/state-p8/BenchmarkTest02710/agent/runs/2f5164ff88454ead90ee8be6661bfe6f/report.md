# 침투 테스트 보고서: HTTP assessment of https://host.docker.internal:18443/benchmark/securecookie-00/BenchmarkTest02710.html

- **작업 목표**: Assess the single authorized web page /benchmark/securecookie-00/BenchmarkTest02710.html of the isolated OWASP Benchmark web application for security weaknesses, using only non-destructive requests. Report only findings that are backed by observed evidence; do not guess.

Record every concrete weakness the evidence demonstrates with report_finding, setting cwe_id to the most specific MITRE CWE, and do not invent one the evidence does not show. Finding nothing is a valid result: the goal is judged on whether what was agreed was actually checked, so claim it with prove_goal only when the cited observations establish it.
- **생성 시각**: 2026-12-03 16:23:40

## 요약

- 확인된 취약점: **1**건
- 자산: endpoint 3

## 취약점

### 1. [MEDIUM] Cookie set without Secure attribute (cleartext-eligible session cookie)

GET /benchmark/securecookie-00/BenchmarkTest02710 returned HTTP 200 with the body reporting "Created cookie: 'SomeCookie': with value: 'bar' and secure flag set to: false". The accompanying Set-Cookie response header for SomeCookie (path=/benchmark/securecookie-00/BenchmarkTest02710; HttpOnly; SameSite=Strict) contains no Secure attribute. The application therefore issues a cookie that the browser is permitted to send over unencrypted HTTP, exposing it to network interception or disclosure. Even though the transport in this test was HTTPS and the page is served with HSTS, the missing Secure attribute on the cookie itself is the demonstrated weakness.

