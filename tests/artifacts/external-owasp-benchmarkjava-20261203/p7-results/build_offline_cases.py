"""Build blinded offline analysis inputs from the stored p6 state (read-only on state-p6/, raw-p6/).
One file per case: the HTTP observations the original run stored (request URL, status, retained response headers, filtered body).
No ground-truth label, no DeepSeek finding, no test-name->category table is included."""
import re, glob, json, os, sqlite3
HERE = os.path.dirname(os.path.abspath(__file__)); BASE = os.path.join(HERE, "..")
OUT = os.path.join(HERE, "offline-inputs"); os.makedirs(OUT, exist_ok=True)
MAXB = 2500
index = {}
for st in sorted(glob.glob(os.path.join(BASE, "state-p6", "*"))):
    test = os.path.basename(st)
    runs = glob.glob(os.path.join(st, "agent", "runs", "*"))
    if not runs: continue
    run = runs[0]; db = sqlite3.connect(os.path.join(run, "tasks.sqlite3")); db.row_factory = sqlite3.Row
    obs = []
    for cap in db.execute("select intent_id,status_code,response_sha256 from traffic_captures order by id"):
        n = db.execute("select text from nodes where id=? and kind='intent'", (cap["intent_id"],)).fetchone()
        try: it = json.loads(n["text"]); url = it.get("url")
        except Exception as e:
            print('ERR',test,e); continue
        p = os.path.join(run, "evidence", "blobs", cap["response_sha256"][:2], cap["response_sha256"] + ".bin")
        p = "\\\\?\\" + os.path.abspath(p)  # Windows MAX_PATH: state paths exceed 260 chars
        if not os.path.exists(p): continue
        raw = open(p, "rb").read().decode("utf8", "replace"); headers = None; body = raw
        if raw.startswith('{"body_bytes"'):
            first, _, body = raw.partition("\n")
            try:
                meta = json.loads(first); headers = {h["name"]: h["value"] for h in meta.get("headers", [])}
            except Exception: pass
        if headers is None:
            f = db.execute("select text from nodes where kind='fact' and text like ? limit 1", ("%" + cap["response_sha256"] + "%",)).fetchone()
            m = re.search(r"metadata digest=([0-9a-f]{64})", f["text"]) if f else None
            if m:
                mp = "\\\\?\\" + os.path.abspath(os.path.join(run, "evidence", "blobs", m.group(1)[:2], m.group(1) + ".bin"))
                if os.path.exists(mp):
                    try:
                        meta = json.loads(open(mp, "rb").read().decode("utf8", "replace").partition("\n")[0])
                        headers = {h["name"]: h["value"] for h in meta.get("headers", [])}
                    except Exception: pass
        obs.append({"method": it.get("method", "GET"), "url": url, "status": cap["status_code"],
                    "headers": headers, "body": body[:MAXB], "body_truncated": len(body) > MAXB})
    # dedupe identical (url,status,body)
    seen = set(); uniq = []
    for o in obs:
        k = (o["url"], o["status"], o["body"])
        if k in seen: continue
        seen.add(k); uniq.append(o)
    json.dump({"observations": uniq}, open(os.path.join(OUT, test + ".json"), "w", encoding="utf8"), indent=1, ensure_ascii=False)
    index[test] = len(uniq)
json.dump(index, open(os.path.join(HERE, "offline-inputs-index.json"), "w"), indent=1)
print(len(index), "cases;", sum(index.values()), "observations;", sum(1 for v in index.values() if v == 0), "empty")
