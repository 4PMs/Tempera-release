import json,glob,sqlite3,os,sys
from urllib.parse import urlsplit,parse_qsl
A="C:/Users/info/Documents/Tempera-release/tests/artifacts/external-owasp-benchmarkjava-20261203"
res={r["test"]:r for r in json.load(open("results-final.json",encoding="utf-8"))["rows"]}
flags=json.load(open("derived/case-flags.json"))
UNS={"crypto","hash","weakrand","trustbound"}
out=[]
for t,r in sorted(res.items()):
    if not (r["real"] and not r["tiers"]["raw"]): continue
    db=sqlite3.connect("file:"+glob.glob(f"{A}/state-p6/{t}/agent/runs/*/tasks.sqlite3")[0]+"?mode=ro",uri=True)
    intents=db.execute("select id,state,text,status_reason from nodes where kind='intent'").fetchall()
    done_probe=0; done=0; urls=[]
    for _id,st,tx,rs in intents:
        try: j=json.loads(tx)
        except: j={}
        q=parse_qsl(urlsplit(j.get("url") or "").query,keep_blank_values=True)
        if st=="done":
            done+=1; done_probe+= bool(q)
        urls.append((st,rs,j.get("url","")[-70:]))
    recs=db.execute("select cwe_id,status,name from finding_records").fetchall()
    sh=json.load(open(f"raw/{t}/verification-shadow.json",encoding="utf-8")) if os.path.exists(f"raw/{t}/verification-shadow.json") else {}
    rep=json.load(open(f"raw/{t}/finding-verification.json",encoding="utf-8"))
    nfind_prod=len(rep.get("findings") or rep.get("items") or []) if isinstance(rep,dict) else 0
    fl=flags[t]
    out.append(dict(test=t,cat=r["category"],term=r["term"],status=r["status"],fclass=r["failure_class"],intents=len(intents),done=done,done_with_input=done_probe,
        db_findings=[(c,s) for c,s,_ in recs], any_finding=r.get("any_finding"), findings=r.get("findings"),
        cred_refused=fl["sensitive_key_refused"],dup_variant=fl["duplicate_denied_value_variant"],dup_true=fl["duplicate_denied_true"],scope=fl["scope_refused"],verif_blocked=fl["intent_verification_blocked"],exec_other=fl["execution_error_other"]))
for o in out: print({k:v for k,v in o.items()})
json.dump(out,open("fn-raw.json","w"),indent=1)
