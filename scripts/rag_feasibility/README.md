# Lightweight security-knowledge RAG — offline feasibility (not integrated)

Status: **tooling built and verified up to the model call; the OFF/ON comparison has NOT been run** (no `DEEPSEEK_API_KEY` in
the session environment). No result below is a measured RAG effect. Nothing here is wired into Strategy, Verification, RoE or the Gateway.

## Reuse check of the repository
- `apps/console/backend/archive_memory.py`: SQLite store of past-Run *findings* with hash embeddings. Not a security knowledge base;
  it holds Run results, so it must not be the retrieval source here (it would also leak the Run's own conclusions).
- `apps/console/backend/data/cwe_reference.json`: CWE v5.0 id/name/abstraction/status only (no definitions). `scenario_cwe_overrides.json`: scenario labels.
- Reused: Python `sqlite3` FTS5 (BM25) — no vector DB, embedding server, graph DB or new container; the product's
  `DeepSeekProvider` and `DEEPSEEK_API_KEY` variable for the model call.

## Pieces
| file | role |
|---|---|
| `kb_build.py` | Builds `rag-eval/kb.sqlite3` from MITRE CWE v5.0 XML, OWASP ASVS 5.0, WSTG, Cheat Sheet Series (pinned commits in `kb-manifest.json`; 4,541 chunks: CWE 956, ASVS 345, WSTG 1,120, Cheat Sheets 2,120). Each chunk keeps source, version/commit, doc id, URL. Aborts if any chunk mentions `BenchmarkTest`/`expectedresults`/`BenchmarkJava`. |
| `offline_eval.py` | `prepare` (no key), `run` (needs key), `score`. Reads only stored observations (`state-p6/*/tasks.sqlite3` traffic + evidence blobs), never the Run's earlier findings. |
| `../../tests/agent/test_rag_feasibility.py` | Guards: ground truth only read in `cmd_score`/`load_cases`; knowledge marked non-evidence; KB has no Benchmark material. |

Arms: `off`; `on` (retrieval from case-specific observation tokens); `on_hyp` (candidate CWE ids/titles from the OFF output → exact
CWE definition lookup + BM25). `--mask-category` strips `/benchmark/<category>-NN/` and the case id from observations: the
original page path already names the category (`sqli-00`), which inflates CWE classification in **both** arms.

## What was established without the model
1. Observation-driven retrieval is weak on this data. First attempt: 26/44 cases retrieved the identical CWE-345/472/807 set
   (generic tokens `input`, `cookie`, `answer`). After dropping tokens common to >35 % of cases, 5–7 cases retrieve nothing and the rest
   get header/noise CWEs (644, 113, 444). The pages are generic forms; the vulnerability is server-side and absent from the stored bodies.
2. Hypothesis-driven lookup works mechanically (`SQL Injection CWE-89` → CWE-89 definition first), but it only helps when the OFF
   arm already named a candidate, i.e. it can refine classification and evidence-sufficiency judgement, not create evidence.
3. Stored data ceiling: all 44 cases have stored responses, mostly the page itself plus a few probe GETs; `sqli` has 0/4
   input-bearing probes. crypto/hash/weakrand/trustbound were pre-declared unobservable by black-box GET (PROTOCOL.md), so for 16 of 44
   cases any "sufficient" claim is unsupported by construction and is reported separately (`unsupported_cat_sufficient_claims`).
4. Prompt overhead of ON is ≈ +6,000 characters (~1.5k tokens) per case; at deepseek-flash list prices this is cents for 44 cases.

## Interpretation limits (apply to any result)
- Offline analysis of stored GET observations; not a Pentest success rate. Single run per arm at temperature 0; model
  non-determinism is not measured; 44 cases (22 real) give wide intervals — a 1–2 case difference is not evidence.
- Product Runs used model name `deepseek-chat` (answered by deepseek-flash); this tool uses `deepseek-flash`. The OFF arm here is a
  new analysis prompt, not a replay of the product's Strategy/Verification prompts, so OFF is not the original 5/1/21/17 result.

## Run
```
python -I scripts/rag_feasibility/kb_build.py --src <dir with cwe/ asvs/ wstg/ cheatsheets/> --out tests/artifacts/external-owasp-benchmarkjava-20261203/rag-eval/kb.sqlite3 --manifest .../kb-manifest.json
python scripts/rag_feasibility/offline_eval.py prepare [--mask-category]
DEEPSEEK_API_KEY=... python scripts/rag_feasibility/offline_eval.py run --arms off,on,on_hyp [--mask-category]
python scripts/rag_feasibility/offline_eval.py score --arms off,on,on_hyp [--mask-category]
```
Integration decision rule (set before running): integrate only if ON beats OFF on both the plain and `--mask-category` runs in CWE
accuracy among sufficient findings without a rise in FP or in unsupported-category claims, and the gain exceeds the 1–2 case noise band.
