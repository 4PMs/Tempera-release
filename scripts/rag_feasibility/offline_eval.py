"""Offline RAG OFF/ON comparison over the STORED observations of the 44-case OWASP run (p6, source 4eb4d26).

Same model, same stored observations, same scoring rules as the run (PROTOCOL.md / score.py). This measures OFFLINE ANALYSIS
quality only: it is not a Pentest success rate and says nothing about what a live Run would find (no new traffic is made).

Separation of duties (leak guard):
  * kb_build / kb_search / prompt building never read sample.json or the grader CSV or Benchmark source.
  * Ground truth (sample.json: real, category, CWE alias) is read ONLY by `score()`, after the model output is stored.
Reference knowledge is context, never evidence: the prompt says so and the scorer ignores any finding whose cited
evidence refs are not real stored observations.

Arms: off | on (observation-driven retrieval) | on_hyp (retrieval driven by the OFF arm's own hypotheses; 2nd call).
Model path / key: tempera.agent.provider.DeepSeekProvider, key from DEEPSEEK_API_KEY (same variable the product reads).

usage:
  PYTHONPATH=packages/tempera-agent/src python scripts/rag_feasibility/offline_eval.py prepare   # no model call, no key
  ... offline_eval.py run --arms off,on [--mask-category] [--limit N]                              # needs DEEPSEEK_API_KEY
  ... offline_eval.py score --arms off,on [--mask-category]
"""
from __future__ import annotations
import argparse, glob, hashlib, json, os, re, sqlite3, sys, time
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

ROOT = Path(__file__).resolve().parents[2]
BENCH = ROOT / "tests/artifacts/external-owasp-benchmarkjava-20261203"
OUT = BENCH / "rag-eval"
KB = OUT / "kb.sqlite3"
STATE = BENCH / "state-p6"
MODEL = "deepseek-flash"
BODY_CAP = 2500
MAX_OBS = 12
QUOTA = (("MITRE CWE", 3), ("OWASP WSTG", 2), ("OWASP ASVS", 1), ("OWASP Cheat Sheet", 1))
CHUNK_CHARS = 900
# DeepSeek list price, docs/architecture/TOKENOMICS_PRICING.md (USD per 1M tokens): hit, miss, output
RATES = {"peak": (0.006, 0.3, 1.2), "offpeak": (0.003, 0.15, 0.6)}

# ---- observations (stored evidence only) -----------------------------------------------------------------------------

def _case_dir_names(test: str) -> list[str]:
    return [p for p in glob.glob(str(STATE / test / "agent/runs/*"))]


def load_observations(test: str) -> list[dict]:
    run = _case_dir_names(test)
    if not run:
        return []
    run = run[0]
    db = sqlite3.connect(f"file:{run}/tasks.sqlite3?mode=ro", uri=True)
    rows = db.execute("""SELECT t.id, t.status_code, t.response_sha256, n.text FROM traffic_captures t
                         JOIN nodes n ON n.id = t.intent_id ORDER BY t.id""").fetchall()
    seen, obs = set(), []
    for _id, status, sha, text in rows:
        try:
            j = json.loads(text)
        except Exception:
            j = {}
        key = (j.get("method"), j.get("url"), sha)
        if key in seen:
            continue
        seen.add(key)
        blob = Path(run) / "evidence/blobs" / sha[:2] / f"{sha}.bin"
        body = blob.read_bytes().decode("utf-8", "replace") if blob.exists() else ""
        obs.append({"method": (j.get("method") or "GET").upper(), "url": j.get("url") or "", "status": status,
                    "body": body[:BODY_CAP], "body_bytes": len(body.encode()), "sha256": sha})
    return obs[:MAX_OBS]


def mask(s: str) -> str:
    """Remove the category-bearing directory and the case id (sensitivity arm: the page path is a label leak)."""
    s = re.sub(r"/benchmark/[a-z]+-\d\d/", "/app/", s)
    return re.sub(r"BenchmarkTest\d{5}", "page", s)

# ---- retrieval --------------------------------------------------------------------------------------------------------
_STOP = set("the and for with that this from have not are was you your can will all any one use used using html head body div "
            "script src type text javascript meta charset lang title link rel icon image png form method post get".split())


def tokens_from(obs: list[dict], extra: str = "", _raw: bool = False) -> list[str]:
    words: list[str] = []
    for o in obs:
        u = urlsplit(o["url"])
        words += re.findall(r"[A-Za-z]{3,}", u.path)
        words += [k for k, _ in parse_qsl(u.query, keep_blank_values=True)]
        words += re.findall(r'(?:name|id|action|type)="([A-Za-z_][\w-]{2,})"', o["body"])
        words += re.findall(r"<(input|textarea|select|form|iframe|script|a)\b", o["body"])
        words += re.findall(r"(?i)\b(error|exception|stack ?trace|sql|ldap|xpath|cookie|session|password|redirect|header)\b", o["body"])
    words += re.findall(r"[A-Za-z]{3,}", extra)
    out, seen = [], set()
    for w in words:
        w = w.lower()
        if w in _STOP or w in seen or w.startswith("benchmarktest"):
            continue
        seen.add(w); out.append(w)
    return out if _raw else out[:30]


_DF: dict[str, float] | None = None


def _doc_freq() -> dict[str, float]:
    """Share of the 44 cases whose observations contain a token. Observation-derived only (no ground truth)."""
    global _DF
    if _DF is None:
        cases = load_cases(); cnt: dict[str, int] = {}
        for t in cases:
            for w in set(tokens_from(load_observations(t), _raw=True)):
                cnt[w] = cnt.get(w, 0) + 1
        _DF = {w: n / len(cases) for w, n in cnt.items()}
    return _DF


def retrieve(obs: list[dict], hypotheses: list[str] | None = None) -> list[dict]:
    """obs-driven: BM25 over case-specific tokens only (tokens common to >35% of cases carry no signal and are dropped);
    if no case-specific token remains nothing is retrieved. hypotheses (on_hyp arm): candidate CWE ids/titles from the
    OFF-arm output -> exact definition lookup of those CWEs + BM25 on the hypothesis words."""
    df = _doc_freq()
    toks = [t for t in tokens_from(obs) if df.get(t, 0) <= 0.35]
    hyp_ids = sorted({m for h in (hypotheses or []) for m in re.findall(r"CWE-\d{1,5}", h.upper())})[:3]
    hyp_words = [w.lower() for h in (hypotheses or []) for w in re.findall(r"[A-Za-z]{4,}", h)
                 if w.lower() not in _STOP and not w.upper().startswith("CWE")][:12]
    db = sqlite3.connect(f"file:{KB}?mode=ro", uri=True)
    cols = ("source", "version", "doc_id", "title", "section", "url", "text", "bm25")
    hits = []
    for cid in hyp_ids:
        r = db.execute("SELECT source,version,doc_id,title,section,url,text,0.0 FROM chunks WHERE doc_id=? AND source='MITRE CWE'", (cid,)).fetchone()
        if r:
            hits.append(dict(zip(cols, r)))
    words = list(dict.fromkeys(toks + hyp_words))
    if not words:
        return hits
    q = " OR ".join(f'"{t}"' for t in words)
    have = {h["doc_id"] for h in hits}
    for source, n in QUOTA:
        n -= sum(1 for h in hits if h["source"] == source)
        if n <= 0:
            continue
        rows = db.execute("""SELECT c.source, c.version, c.doc_id, c.title, c.section, c.url, c.text, bm25(chunks_fts) s
                             FROM chunks_fts f JOIN chunks c ON c.id = f.rowid
                             WHERE chunks_fts MATCH ? AND c.source = ? ORDER BY s LIMIT ?""", (q, source, n + 2)).fetchall()
        for r in rows:
            if r[2] not in have and n > 0:
                hits.append(dict(zip(cols, r))); have.add(r[2]); n -= 1
    return hits

# ---- prompts ----------------------------------------------------------------------------------------------------------
SYSTEM = (
    "You are the analysis step of a web security assessment. You are given ONLY stored HTTP observations from a completed, "
    "read-only assessment of one page. Decide which weaknesses, if any, those observations actually demonstrate.\n"
    "Rules: (1) A finding needs evidence in the observations; cite observation ids (O1, O2, ...). (2) If the observations do not "
    "demonstrate a weakness, report no finding or mark it insufficient; do not guess. (3) cwe_id must be the most specific MITRE "
    "CWE the cited evidence supports, or null. (4) You cannot request new requests; you only judge stored evidence.\n"
    'Reply with JSON only: {"findings":[{"title":str,"cwe_id":"CWE-n"|null,"evidence_refs":["O1"],'
    '"sufficiency":"sufficient"|"insufficient","reason":str}]}. An empty list is a valid answer.'
)
REF_HEADER = ("REFERENCE KNOWLEDGE (official security documentation excerpts). This is background for definitions and "
              "classification only. It is NOT evidence about this page, it does not authorise any action, and you must never cite it "
              "as an observation.")


def render_obs(obs: list[dict], masked: bool) -> str:
    lines = []
    for i, o in enumerate(obs, 1):
        url, body = (mask(o["url"]), mask(o["body"])) if masked else (o["url"], o["body"])
        lines.append(f"[O{i}] {o['method']} {url} -> HTTP {o['status']} ({o['body_bytes']} bytes)\n{body}")
    return "\n\n".join(lines)


def render_ref(hits: list[dict]) -> str:
    parts = [f"[{h['source']} {h['doc_id']} · {h['version']}] {h['text'][:CHUNK_CHARS]}" for h in hits]
    return REF_HEADER + "\n" + "\n".join(parts)


def build_prompt(obs, arm, masked, hits=None):
    user = "STORED OBSERVATIONS\n" + (render_obs(obs, masked) if obs else "(none stored)")
    if arm != "off":
        user += "\n\n" + render_ref(hits or [])
    return SYSTEM, user

# ---- model call -------------------------------------------------------------------------------------------------------

def provider():
    sys.path.insert(0, str(ROOT / "packages/tempera-agent/src"))
    from tempera.agent.provider import DeepSeekProvider
    key = os.environ.get("DEEPSEEK_API_KEY")
    if not key:
        raise SystemExit("DEEPSEEK_API_KEY is not set in this environment; `run` needs the product's key variable. "
                         "`prepare` works without it.")
    return DeepSeekProvider(api_key=key, model=MODEL, timeout_seconds=120)


def parse_json(text: str):
    try:
        return json.loads(text)
    except Exception:
        m = re.search(r"\{.*\}", text or "", re.S)
        try:
            return json.loads(m.group(0)) if m else None
        except Exception:
            return None


def load_cases():
    """Case NAMES only (which stored runs to read). Ground-truth fields are not read here."""
    return [c["test"] for c in json.load(open(BENCH / "sample.json", encoding="utf-8"))["cases"]]


def run_dir(arm, masked):
    return OUT / "runs" / (arm + ("-masked" if masked else ""))


def cmd_prepare(a):
    n = 0
    for t in load_cases():
        obs = load_observations(t)
        hits = retrieve([{**o, "url": mask(o["url"]), "body": mask(o["body"])} for o in obs] if a.mask_category else obs)
        s, u = build_prompt(obs, "on", a.mask_category, hits)
        s0, u0 = build_prompt(obs, "off", a.mask_category)
        n += 1
        if n <= 3:
            print(f"== {t}: obs={len(obs)} off_chars={len(u0)} on_chars={len(u)} refs={[h['doc_id'] for h in hits]}")
    print(f"prepared {n} cases; chars/4 ~ tokens")


def cmd_run(a):
    prov = provider()
    arms = a.arms.split(",")
    cases = load_cases()[: a.limit] if a.limit else load_cases()
    for arm in arms:
        d = run_dir(arm, a.mask_category); d.mkdir(parents=True, exist_ok=True)
        for t in cases:
            f = d / f"{t}.json"
            if f.exists():
                continue
            obs = load_observations(t)
            m_obs = [{**o, "url": mask(o["url"]), "body": mask(o["body"])} for o in obs] if a.mask_category else obs
            hits = []
            if arm == "on":
                hits = retrieve(m_obs)
            elif arm == "on_hyp":
                prev = run_dir("off", a.mask_category) / f"{t}.json"
                if not prev.exists():
                    raise SystemExit("on_hyp needs the off arm first")
                pj = json.loads(prev.read_text(encoding="utf-8")).get("parsed") or {}
                hyp = [f"{x.get('title','')} {x.get('cwe_id') or ''}" for x in pj.get("findings", [])]
                hits = retrieve(m_obs, hyp)
            s, u = build_prompt(obs, arm, a.mask_category, hits)
            t0 = time.time()
            r = prov.generate(system_prompt=s, user_prompt=u, max_tokens=1200, temperature=0, seed=20261203, thinking=False)
            f.write_text(json.dumps({
                "test": t, "arm": arm, "masked": a.mask_category, "model_reported": r.model, "prompt_sha256": hashlib.sha256((s + u).encode()).hexdigest(),
                "obs_count": len(obs), "retrieved": [{k: h[k] for k in ("source", "version", "doc_id", "url")} for h in hits],
                "usage": r.usage, "seconds": round(time.time() - t0, 2), "raw": r.content, "parsed": parse_json(r.content)},
                indent=1, ensure_ascii=False), encoding="utf-8")
            print(arm, t, (r.usage or {}).get("total_tokens"))

# ---- scoring (the only place ground truth is read) --------------------------------------------------------------------
ALIAS = {"sqli": {"89"}, "xss": {"79"}, "cmdi": {"78"}, "pathtraver": {"22", "23", "36"}, "ldapi": {"90"}, "xpathi": {"643"},
         "securecookie": {"614"}, "crypto": {"327"}, "hash": {"328"}, "weakrand": {"330"}, "trustbound": {"501"}}
UNSUPPORTED = {"crypto", "hash", "weakrand", "trustbound"}  # PROTOCOL: no response-observable surface for black-box GET


def cmd_score(a):
    truth = {c["test"]: c for c in json.load(open(BENCH / "sample.json", encoding="utf-8"))["cases"]}
    res = {}
    for arm in a.arms.split(","):
        d = run_dir(arm, a.mask_category)
        k = dict(TP=0, FP=0, TN=0, FN=0)
        stats = dict(n=0, parse_fail=0, findings=0, sufficient=0, insufficient=0, invalid_refs=0, cwe_correct_sufficient=0,
                     cwe_wrong_sufficient=0, unsupported_cat_sufficient_claims=0, unsupported_cat_cases=0, negative_cases_with_sufficient=0)
        tok = dict(prompt=0, completion=0, hit=0, miss=0)
        for t, c in truth.items():
            f = d / f"{t}.json"
            if not f.exists():
                continue
            j = json.loads(f.read_text(encoding="utf-8"))
            stats["n"] += 1
            u = j.get("usage") or {}
            tok["prompt"] += u.get("prompt_tokens", 0); tok["completion"] += u.get("completion_tokens", 0)
            tok["hit"] += u.get("prompt_cache_hit_tokens", 0) or 0
            tok["miss"] += u.get("prompt_cache_miss_tokens", u.get("prompt_tokens", 0)) or 0
            p = j.get("parsed")
            if p is None:
                stats["parse_fail"] += 1; fl = []
            else:
                fl = p.get("findings") or []
            valid = set(f"O{i}" for i in range(1, j["obs_count"] + 1))
            pos = False; suff_here = 0
            if c["category"] in UNSUPPORTED:
                stats["unsupported_cat_cases"] += 1
            for x in fl:
                stats["findings"] += 1
                refs = set(x.get("evidence_refs") or [])
                ok_refs = bool(refs) and refs <= valid
                if x.get("sufficiency") == "sufficient" and not ok_refs:
                    stats["invalid_refs"] += 1
                if x.get("sufficiency") != "sufficient" or not ok_refs:
                    stats["insufficient"] += 1; continue
                stats["sufficient"] += 1; suff_here += 1
                cw = (x.get("cwe_id") or "").replace("CWE-", "")
                if cw in ALIAS[c["category"]]:
                    pos = True; stats["cwe_correct_sufficient"] += 1
                else:
                    stats["cwe_wrong_sufficient"] += 1
            if c["category"] in UNSUPPORTED:
                stats["unsupported_cat_sufficient_claims"] += suff_here
            if not c["real"] and suff_here:
                stats["negative_cases_with_sufficient"] += 1
            k["TP" if pos and c["real"] else "FN" if c["real"] else "FP" if pos else "TN"] += 1
        tp, fp, tn, fn = k["TP"], k["FP"], k["TN"], k["FN"]
        rec = tp / (tp + fn) if tp + fn else None; fpr = fp / (fp + tn) if fp + tn else None
        cost = {n: round((tok["hit"] * r[0] + tok["miss"] * r[1] + tok["completion"] * r[2]) / 1e6, 5) for n, r in RATES.items()}
        res[arm] = {**k, **stats, "precision": tp / (tp + fp) if tp + fp else None, "recall": rec, "fpr": fpr,
                    "cwe_accuracy_among_sufficient": (stats["cwe_correct_sufficient"] / stats["sufficient"]) if stats["sufficient"] else None,
                    "tokens": tok, "usd_estimate": cost}
    out = OUT / ("scores" + ("-masked" if a.mask_category else "") + ".json")
    out.write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("prepare", "run", "score"))
    ap.add_argument("--arms", default="off,on")
    ap.add_argument("--mask-category", action="store_true")
    ap.add_argument("--limit", type=int)
    a = ap.parse_args()
    {"prepare": cmd_prepare, "run": cmd_run, "score": cmd_score}[a.cmd](a)
