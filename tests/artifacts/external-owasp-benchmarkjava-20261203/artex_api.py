import sys,hmac,hashlib,base64,json,time,urllib.request,subprocess,os
def token():
    key=subprocess.run(["docker","exec","artexcmp-artex-1","cat","/app/keys/jwt.key"],capture_output=True).stdout.strip()
    ver=int(open(os.environ["TEMP"]+"/artex-pwdver.txt").read().strip() or 0)
    b=lambda x:base64.urlsafe_b64encode(x).decode().rstrip('=')
    h=b(json.dumps({'alg':'HS256','typ':'JWT'}).encode());n=int(time.time())
    p=b(json.dumps({'sub':'ARTEX','pwd':ver,'iat':n,'exp':n+86400}).encode())
    return h+'.'+p+'.'+b(hmac.new(key,(h+'.'+p).encode(),hashlib.sha256).digest())
def api(method,path,body=None,base="http://127.0.0.1:18787"):
    r=urllib.request.Request(base+path,data=json.dumps(body).encode() if body is not None else None,method=method,headers={"Authorization":"Bearer "+token(),"Content-Type":"application/json"})
    return json.loads(urllib.request.urlopen(r,timeout=60).read() or b"{}")
if __name__=="__main__":
    d=api("GET","/api/llm/profiles"); items=d if isinstance(d,list) else d.get("profiles",d)
    print([{k:v for k,v in x.items() if not any(s in k.lower() for s in("key","secret","token"))} for x in items])
