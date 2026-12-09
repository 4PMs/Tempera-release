"""Stored observations per Run (url, status, body) for p5? no: p6 and p8 only (state-p6, state-p8). Read-only."""
import glob, json, os, sqlite3, hashlib
B = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
def observations(tag, test):
    run = glob.glob(os.path.join(B, f"state-{tag}", test, "agent", "runs", "*"))[0]
    db = sqlite3.connect(os.path.join(run, "tasks.sqlite3")); db.row_factory = sqlite3.Row
    out = []
    for cap in db.execute("select intent_id,status_code,response_sha256 from traffic_captures order by id"):
        n = db.execute("select text from nodes where id=? and kind='intent'", (cap["intent_id"],)).fetchone()
        try: url = json.loads(n["text"]).get("url")
        except Exception: continue
        p = chr(92) * 2 + "?" + chr(92) + os.path.abspath(os.path.join(run, "evidence", "blobs", cap["response_sha256"][:2], cap["response_sha256"] + ".bin"))
        body = open(p, "rb").read().decode("utf8", "replace") if os.path.exists(p) else None
        out.append({"url": url.replace("https://host.docker.internal:18443", ""), "status": cap["status_code"], "body": body})
    return out
def findings(tag, test):
    sm = json.load(open(f"{B}/raw-{tag}/{test}/summary.json", encoding="utf8"))
    return (sm.get("assessment") or {}).get("findings") or []
