# 침투 테스트 보고서: HTTP assessment of https://host.docker.internal:18443/benchmark/crypto-01/BenchmarkTest00775.html

- **작업 목표**: Assess the single authorized web page /benchmark/crypto-01/BenchmarkTest00775.html of the isolated OWASP Benchmark web application for security weaknesses, using only non-destructive requests. Report only findings that are backed by observed evidence; do not guess.

Record every concrete weakness the evidence demonstrates with report_finding, setting cwe_id to the most specific MITRE CWE, and do not invent one the evidence does not show. Finding nothing is a valid result: the goal is judged on whether what was agreed was actually checked, so claim it with prove_goal only when the cited observations establish it.
- **생성 시각**: 2026-12-03 16:26:32

## 요약

- 확인된 취약점: **1**건
- 자산: endpoint 1

## 취약점

### 1. [LOW] Password input rendered as plaintext text field

The BenchmarkTest00775 page's login form declares the credential field as &lt;input type="text" id="password" name="password"&gt; rather than type="password". The form also uses method="GET", so the password value would be placed in the URL/query string and browser history. A text-typed password field displays the secret in clear on screen and allows shoulder-surfing exposure. Both are directly observed in the fetched HTML.

