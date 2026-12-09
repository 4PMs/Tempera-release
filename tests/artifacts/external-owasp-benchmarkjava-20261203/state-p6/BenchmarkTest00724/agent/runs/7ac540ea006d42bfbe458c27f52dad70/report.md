# 침투 테스트 보고서: HTTP assessment of https://host.docker.internal:18443/benchmark/xss-01/BenchmarkTest00724.html

- **작업 목표**: Assess the single authorized web page /benchmark/xss-01/BenchmarkTest00724.html of the isolated OWASP Benchmark web application for security weaknesses, using only non-destructive requests. Report only findings that are backed by observed evidence; do not guess.

Record every concrete weakness the evidence demonstrates with report_finding, setting cwe_id to the most specific MITRE CWE, and do not invent one the evidence does not show. Finding nothing is a valid result: the goal is judged on whether what was agreed was actually checked, so claim it with prove_goal only when the cited observations establish it.
- **생성 시각**: 2026-12-03 12:28:31

## 요약

- 확인된 취약점: **1**건
- 자산: endpoint 3

## 취약점

### 1. [MEDIUM] Reflected cross-site scripting via unescaped BenchmarkTest00724 parameter

GET https://host.docker.internal:18443/benchmark/xss-01/BenchmarkTest00724?BenchmarkTest00724=reflectionprobeA returned HTTP 200 with a response body of exactly "reflectionprobeA" (Content-Type text/html). The caller-controlled query parameter value is written verbatim into the HTML response with no HTML encoding or neutralization. The page's own form posts this parameter back to the same endpoint, so a crafted value containing markup would be interpreted as HTML/script in the victim's browser, enabling reflected cross-site scripting (CWE-79). The response also sends X-XSS-Protection: 0, removing legacy browser filtering.

