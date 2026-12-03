# 침투 테스트 보고서: HTTP assessment of https://host.docker.internal:18443/benchmark/trustbound-01/BenchmarkTest02086.html

- **작업 목표**: Assess the single authorized web page /benchmark/trustbound-01/BenchmarkTest02086.html of the isolated OWASP Benchmark web application for security weaknesses, using only non-destructive requests. Report only findings that are backed by observed evidence; do not guess.

Record every concrete weakness the evidence demonstrates with report_finding, setting cwe_id to the most specific MITRE CWE, and do not invent one the evidence does not show. Finding nothing is a valid result: the goal is judged on whether what was agreed was actually checked, so claim it with prove_goal only when the cited observations establish it.
- **생성 시각**: 2026-12-03 12:31:51

## 요약

- 확인된 취약점: **1**건
- 자산: endpoint 1

## 취약점

### 1. [LOW] Content-Security-Policy allows unsafe-inline and unsafe-eval in default-src

The page is served with a Content-Security-Policy whose default-src is "'unsafe-inline' 'unsafe-eval' 'self'". Allowing unsafe-inline and unsafe-eval globally in default-src means inline scripts and eval-family constructs are permitted wherever mitigation relies on default-src; this substantially weakens the script-injection mitigation the CSP is meant to provide for this page (which loads jQuery and inline-capable utilities). Observed directly in the response headers of the GET to BenchmarkTest02086.html.

