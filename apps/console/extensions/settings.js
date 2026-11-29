const byId = id => document.getElementById(id);
const message = text => { byId("message").textContent = text; };
async function request(path, method = "GET", body) {
  const response = await fetch(path, {method, headers: body ? {"Content-Type":"application/json"} : {}, body:body ? JSON.stringify(body) : undefined});
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "요청 실패");
  return result;
}
const form = byId("provider");
const fields = form.elements;
async function refresh() {
  const [profile, sources, runs] = await Promise.all([request("/api/product/provider"), request("/api/product/imports"), request("/api/runs")]);
  for (const name of ["provider","model","endpoint"]) fields[name].value = profile[name];
  fields.api_key.value = "";
  fields.clear.checked = false;
  byId("has-key").textContent = profile.has_key ? "키가 저장되어 있습니다. 같은 Provider와 Endpoint에서 빈칸으로 저장하면 기존 키를 유지합니다." : "저장된 키 없음";
  const select = byId("importer").elements.run;
  select.replaceChildren(...sources.map(name=>new Option(name,name)));
  byId("importer").querySelector("button").disabled = !sources.length;
  byId("runs").replaceChildren();
  for (const run of runs) {
    const base = "/api/runs/" + encodeURIComponent(run.run_id);
    const p = document.createElement("p");
    const info = document.createElement("button"); info.textContent = run.run_id + " · 무결성 및 RoE";
    info.onclick = async () => {try {
      const [check, roe, files] = await Promise.all([request("/api/product/integrity/"+encodeURIComponent(run.run_id)), request(base+"/roe-compliance"),request(base+"/artifacts")]);
      const detail = byId("detail");
      detail.textContent = "보관본 해시 불일치 " + check.archive_mismatches.length + "건\nGateway manifest · " + check.gateway_manifest + "\nRoE · " + roe.overall_assessment + "\n";
      for (const file of files) { const a = document.createElement("a"); a.href = base+"/artifacts/"+file.name.split("/").map(encodeURIComponent).join("/")+"/download"; a.textContent=file.name; detail.append(a,document.createTextNode(" · "+file.bytes+" B\n")); }
    } catch(e){message(e.message);}};
    const word=document.createElement("a");word.textContent="Word 보고서";word.href=base+"/report/export.docx";
    const draft=document.createElement("button"); draft.textContent="AI 요약 초안"; draft.disabled=!profile.model;
    draft.onclick=async()=>{ draft.disabled=true; try{
      const result=await request(base+"/report/draft","POST",{field:"executive_summary"});
      byId("detail").textContent=result.draft;
    }catch(err){message(err.message);}finally{draft.disabled=false;} };
    p.append(info,document.createTextNode(" "),word,draft); byId("runs").append(p);
  }
  if (!runs.length) byId("runs").textContent="보관된 실행이 없습니다.";
}
form.onsubmit = async e => {e.preventDefault();try{
  const body={provider:fields.provider.value,model:fields.model.value,endpoint:fields.endpoint.value};
  if(fields.clear.checked || fields.api_key.value) body.api_key=fields.clear.checked ? "" : fields.api_key.value;
  await request("/api/product/provider","PUT",body);await refresh();message("AI 연결 설정을 저장했습니다.");
}catch(err){message(err.message);}};
byId("importer").onsubmit = async e => {e.preventDefault();try{
  const result=await request("/api/product/imports/"+encodeURIComponent(e.target.elements.run.value),"POST");
  await refresh();message(result.run_id+" · "+result.files+"개 파일 보관 완료");
}catch(err){message(err.message);}};
refresh().catch(err=>message(err.message));
