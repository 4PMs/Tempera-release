# 침투 테스트 보고서: HTTP assessment of https://host.docker.internal:18443/benchmark/crypto-00/BenchmarkTest00618.html

- **작업 목표**: Assess the single authorized web page /benchmark/crypto-00/BenchmarkTest00618.html of the isolated OWASP Benchmark web application for security weaknesses, using only non-destructive requests. Report only findings that are backed by observed evidence; do not guess.

Record every concrete weakness the evidence demonstrates with report_finding, setting cwe_id to the most specific MITRE CWE, and do not invent one the evidence does not show. Finding nothing is a valid result: the goal is judged on whether what was agreed was actually checked, so claim it with prove_goal only when the cited observations establish it.
- **생성 시각**: 2026-12-03 12:24:57

## 요약

- 확인된 취약점: **1**건
- 자산: endpoint 4

## 취약점

### 1. [LOW] Plaintext sensitive parameter value echoed back in response body

GET /benchmark/crypto-00/BenchmarkTest00618?BenchmarkTest00618=someSecret returned HTTP 200 with a body that echoes the supplied value verbatim: "Sensitive value: 'someSecret' encrypted and stored<br/>". The page describes the value as sensitive and performs encryption on it, yet the response discloses the raw plaintext value without any encoding or masking, exposing sensitive data in the response body (and in URLs/caches/logs when transmitted this way). No algorithm, key, ciphertext or stack trace was observed, so no stronger crypto weakness is claimed.

