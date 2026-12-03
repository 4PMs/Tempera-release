# 침투 테스트 보고서: HTTP assessment of https://host.docker.internal:18443/benchmark/crypto-01/BenchmarkTest01486.html

- **작업 목표**: Assess the single authorized web page /benchmark/crypto-01/BenchmarkTest01486.html of the isolated OWASP Benchmark web application for security weaknesses, using only non-destructive requests. Report only findings that are backed by observed evidence; do not guess.

Record every concrete weakness the evidence demonstrates with report_finding, setting cwe_id to the most specific MITRE CWE, and do not invent one the evidence does not show. Finding nothing is a valid result: the goal is judged on whether what was agreed was actually checked, so claim it with prove_goal only when the cited observations establish it.
- **생성 시각**: 2026-12-03 16:13:00

## 요약

- 확인된 취약점: **1**건
- 자산: endpoint 3

## 취약점

### 1. [MEDIUM] Sensitive value echoed back in plaintext response ("encrypted and stored" but returned readable)

GET /benchmark/crypto-01/BenchmarkTest01486?BenchmarkTest01486=abcdefghijklmnop returned HTTP 200 with body "Sensitive value: 'abcdefghijklmno' encrypted and stored". The response claims the value was encrypted and stored, yet the (truncated by one character) plaintext value is returned to the client verbatim in the page body. This demonstrates mishandling of sensitive data: the supposedly protected value is disclosed in cleartext in the HTTP response rather than being encrypted, so an attacker able to read the response recovers the sensitive input. Note the echoed value is truncated to the first 15 characters, indicating the app truncates/normalizes input before a claimed crypto operation.

