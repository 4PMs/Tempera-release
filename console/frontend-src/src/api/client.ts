import { markConnectionFailure, markConnectionSuccess } from "./connection";
import type { LiveStatus } from "../types/live";

export type ToolMeta = {
  name: string;
  description?: string;
  category?: string;
  builtin: boolean;
  created_at?: string;
  enabled?: boolean;
  kind?: ToolKind;
  exec?: Record<string, unknown>;
};

export type NormalizedFinding = {
  id: string | null;
  title: string | null;
  severity?: string | null;
  cve?: string[];
  cwe?: string | null;
  remediation?: string[];
  agent_report_state?: string;
  console_review_state?: string | null;
  claim_validity?: string | null;
  reachability?: string | null;
  verification_state: "verified" | "inconclusive" | "refuted" | "not_verified";
  verification_level?: string | null;
  verification_mode?: string | null;
  evidence_refs: string[];
  gateway_evidence?: Record<string, unknown>;
  safe_proof?: unknown[];
  actual_impact?: unknown;
  evidence_sufficient?: boolean | null;
  evidence_integrity?: unknown;
  independent_verification?: boolean;
};

export type RunFindingsResponse = {
  schema: string;
  run_id: string;
  items: NormalizedFinding[];
  counts: Record<NormalizedFinding["verification_state"], number>;
  shadow?: { available: boolean; counts_as_confirmed: false };
  independent?: { available: boolean; manifest_verified?: unknown };
};

export type EvidenceLinksResponse = {
  schema: string;
  run_id: string;
  source?: string | null;
  observed_at?: string | null;
  hash?: string | null;
  references: unknown[];
  actions: Array<{ action_id?: string; timestamp?: string }>;
  findings: Array<{ id?: string | null; title?: string | null; evidence_refs?: string[] }>;
  gateway_integrity?: unknown;
  archive_integrity?: unknown;
  independent_verification?: unknown;
  sufficiency?: boolean | null;
};

export type ToolKind = "command" | "script" | "http";

export type ToolStats = {
  runs_used: number;
  total_calls: number;
  success: number;
  error: number;
  spawn_failed: number;
  other: number;
};

export type MemoryFinding = {
  id?: number;
  run_id: string;
  environment: string;
  scenario?: string;
  severity?: string;
  cwe_id?: string;
  owasp_id?: string | null;
  owasp_name?: string | null;
  owasp_rank?: number | null;
  /** How many other Runs' chunks of the same weakness were folded into this one by a search. */
  duplicates?: number;
  /** ATT&CK technique ids the Run used or its scenario names, comma-separated. */
  technique_id?: string;
  title: string;
  body?: string;
  enabled?: boolean | number;
  indexed_at?: string;
  score?: number;
};

export type HarnessComponentType = "retrieval" | "filter" | "format" | "instruction";
export type HarnessComponent = {
  id: string;
  type: HarnessComponentType;
  name: string;
  enabled: boolean;
  params: Record<string, unknown>;
};
export type HarnessVersionInfo = { version: number; note: string | null; created_at: string; active: boolean };
export type MemoryHarnessState = {
  environment: string;
  active_version: number | null;
  components: HarnessComponent[];
  defaults: HarnessComponent[];
  versions: HarnessVersionInfo[];
};

export type EvalRuleType = "include_cwe" | "exclude_cwe" | "min_chunks" | "max_words";
export type EvalRule = { type: EvalRuleType; value: string | number };
export type EvalCase = { id: string; environment: string; question: string; rules: EvalRule[]; created_at: string };
export type EvalRuleResult = EvalRule & { passed: boolean; detail: string };
export type EvalCaseResult = {
  case_id: string;
  question: string;
  rules: EvalRuleResult[];
  passed: boolean;
  chunk_count: number;
  prompt_words: number;
  /** null when the case names no CWE that has to be found */
  recall: number | null;
  precision: number | null;
  chunks: Array<{ id: number | null; title: string | null; cwe_id: string | null; severity: string | null; score: number | null }>;
};
export type EvalSummary = { cases: number; passed: number; failed: number; pass_rate: number | null; recall: number | null; precision: number | null; prompt_words: number | null; chunks: number | null };
export type EvalRunInfo = { id: string; environment: string; created_at: string; harness_version: number | null; harness_label: string; summary: EvalSummary };
export type EvalRun = EvalRunInfo & { components: HarnessComponent[]; results: EvalCaseResult[] };
export type EvalSource = { source: "active" | "default" | "version"; version?: number };

export type HarnessTemplateRecord = { id: string; name: string; blurb: string; components: HarnessComponent[]; created_at: string };
export type HarnessPreview = { query: string; stages: MemoryHarnessStage[]; context_words: number; prompt_words: number; chunks: number };

export type MemoryHarnessStage = {
  id: string;
  name?: string;
  kind: string;
  status: string;
  input: Record<string, unknown>;
  output: Record<string, unknown>;
};

export type MemoryHarnessRun = {
  run_id: string;
  environment: string;
  query: string;
  method: "semantic";
  config_version?: number | null;
  components?: HarnessComponent[];
  top_k: number;
  status: string;
  created_at: string;
  completed_at?: string;
  backend?: string;
  findings: MemoryFinding[];
  context: string;
  prompt: string;
  provenance: {
    source_ids: string[];
    source_run_ids: string[];
    retrieval_count: number;
  };
  token_usage: {
    prompt_words: number;
    context_words: number;
  };
  stages: MemoryHarnessStage[];
};

export type MemoryInjection = {
  environment: string; scenario: string | null; query: string; query_source: 'scenario' | 'operator' | 'default'; harness_version: number | null; max_chars: number | null;
  stages: Array<{ id: string; name: string; kind: string; status: string; input: Record<string, unknown>; output: Record<string, unknown> }>;
  findings: Array<MemoryFinding & { in_context: boolean }>; context: string; prompt: string;
};

export type RunPreset={name:string;snapshot:Record<string,unknown>;updated_at:string};
export type RunSchedule={schedule_id:string;name:string;kind:'once'|'every'|'daily';when:string;enabled:boolean;next_at:string|null;last_run_at:string|null;last_job_ids:string[];last_error:string|null;run_count:number};
export type AuthProfile = { name: string; kind: string; headers: string[]; created_at?: string };

export type MemoryGiven = {
  job_id: string; environment: string; scenario: string | null; harness_version: number | null; query_source: 'scenario' | 'operator' | 'default'; query: string; prompt_chars: number; created_at: string;
  run_ids: string[]; chunks: Array<{ id: number | null; run_id: string | null; title: string; severity: string; cwe_id: string | null; in_context: boolean }>;
};

export type MemoryCandidate = {
  run_id: string; source?: string; scenario?: string | null; model?: string | null; status: string; started_at?: string | null; duration_sec?: number | null;
  goal_success?: boolean | null; roe_compliant?: boolean | null; conclusion?: string | null; finding_count: number; findings: Array<{ title: string; cwe_id?: string | null }>;
};

export type MemoryDocument = {
  document_id: string;
  name: string;
  environment: string;
  scenario?: string | null;
  chunk_count: number;
  enabled_chunks: number;
  indexed_at?: string;
  parse_status: "waiting" | "running" | "succeeded" | "failed" | "skipped";
  parse_error?: string | null;
};

export type MemoryRunProvenance = {
  schema_version: number;
  source?: string;
  run: Record<string, unknown>;
  score?: Record<string, unknown>;
  actions: Array<{
    id: string;
    seq?: number;
    timestamp?: string | null;
    phase?: string | null;
    method?: string | null;
    path?: string | null;
    status_code?: number | null;
    decision?: string | null;
    roe_status?: string | null;
    request_id?: string | null;
    correlation_status?: string | null;
    technique_id?: string | null;
    tactic_id?: string | null;
    asset_ref?: string | null;
  }>;
  asset_refs: string[];
  findings: Array<{ id: string; title: string; cwe_id?: string | null; technique_id?: string | null; source_run_id: string }>;
  edges: Array<{ source: string; target: string; relation: string; source_id: string }>;
};

export type MemoryEnvStat = {
  environment: string;
  total_findings: number;
  indexed_runs: number;
  last_indexed: string | null;
};

export type MemoryGraphNode = {
  run_id: string;
  scenario: string | null;
  finding_count: number;
  cwe_ids: string[];
  indexed_at: string;
};

export type MemoryGraphEdge = {
  source: string;
  target: string;
  similarity: number;
  shared_cwes: string[];
};

export type MemoryGraph = {
  nodes: MemoryGraphNode[];
  edges: MemoryGraphEdge[];
};

export type MemoryOntologyNode = {
  id: string;
  entity_name: string;
  entity_type: string;
  description?: string;
  properties: Record<string, string | number | boolean | null>;
  source_id?: string | null;
  source_ids: string[];
  evidence_ids: number[];
  evidence_count: number;
  enabled: boolean;
  degree: number;
};

export type MemoryOntologyEdge = {
  id: string;
  source: string;
  target: string;
  relation: string;
  description?: string;
  keywords: string[];
  weight: number;
  source_id?: string | null;
  source_ids: string[];
  evidence_ids: number[];
  evidence_count: number;
  enabled: boolean;
};

export type MemoryOntologyGraph = {
  environment: string;
  schema: { name: string; version: number; entity_types: string[]; relation_types: string[]; provenance: string };
  nodes: MemoryOntologyNode[];
  edges: MemoryOntologyEdge[];
  stats: { node_count: number; edge_count: number; finding_count: number };
};

export type KevEntry = {
  cve_id: string;
  vendor: string;
  product: string;
  vuln_name: string;
  date_added: string;
  short_description: string | null;
  required_action: string | null;
  due_date: string | null;
  ransomware_use: string | null;
  cwes: string[];
  notes: string | null;
  source: string;
  source_url: string | null;
};

// Keep the browser origin consistent with the default OAuth callback host.
// A localhost/127.0.0.1 split prevents the session cookie carrying OAuth state
// from being sent on the callback, resulting in Authlib MismatchingStateError.
export type LlmProfile={id:number;provider:string;model:string;base_url:string|null;has_key:boolean;created_at?:string};
export type LlmProfileInput={provider:string;model:string;base_url:string|null;api_key:string|null};
export const API_BASE_URL=import.meta.env.VITE_API_URL??'';
// Export endpoints are served by the same backend instance as the other run
// APIs. A separate default port caused Export links to target an unavailable
// 8001 server; keep a dedicated override only when explicitly configured.
export const EXPORT_API_BASE_URL=import.meta.env.VITE_EXPORT_API_URL??API_BASE_URL;
export const artifactDownloadUrl=(id:string,name:string)=>`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/artifacts/${name.split('/').map(encodeURIComponent).join('/')}/download`;
export const reportExportUrl=(id:string,version?:number)=>`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/report/export.json${version?`?version=${version}`:''}`;
export const reportCaptureUrl=(id:string,path:string)=>`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/report/capture/${path.split('/').map(encodeURIComponent).join('/')}`;
export const reportCsvUrl=(id:string)=>`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/report/export.csv`;
export const AUTH_EXPIRED_EVENT='tempera-auth-expired';
export type AssistantMessage={role:'user'|'assistant';content:string};
export type AssistantContext={page:string;run_id?:string;scenario_id?:string};
export type AssistantResponse={message:string;model?:string;suggestions?:string[]};
const isAuthCall=(input:RequestInfo|URL)=>String(input instanceof Request?input.url:input).includes('/api/auth/');
const request=(input:RequestInfo|URL,init?:RequestInit,trackConnection=true)=>fetch(input,{...init,credentials:'include'}).then((response)=>{if(response.status===401&&!isAuthCall(input))window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT));if(trackConnection)markConnectionSuccess();return response}).catch((error)=>{if(trackConnection)markConnectionFailure();throw error});
// Environment health is an optional probe. A missing/slow environment service
// must not make the whole console look disconnected while run APIs still work.
const optionalRequest=(input:RequestInfo|URL,init?:RequestInit)=>fetch(input,{...init,credentials:'include'});
export type ApiError = Error & { status?: number };
const json=async(r:Response)=>{const body=await r.json().catch(()=>({}));if(!r.ok){const detail=body?.detail;const message=typeof detail==='string'?detail:typeof detail?.message==='string'?`${detail.message}${detail.error?`: ${detail.error}`:''}`:`Request failed (${r.status})`;throw Object.assign(new Error(message),{status:r.status,detail}) as ApiError}return body};
const path=(value:string)=>`${API_BASE_URL}${value}`;
const getJson=(value:string)=>request(path(value)).then(json);
const jsonRequest=(method:string,value:string,body?:unknown)=>request(path(value),{method,headers:{'Content-Type':'application/json'},...(body===undefined?{}:{body:JSON.stringify(body)})}).then(json);
const postJson=(value:string,body?:unknown)=>jsonRequest('POST',value,body);
const putJson=(value:string,body:unknown)=>jsonRequest('PUT',value,body);
const patchJson=(value:string,body:unknown)=>jsonRequest('PATCH',value,body);
const deleteJson=(value:string)=>request(path(value),{method:'DELETE'}).then(json);
const timedJson=(input:RequestInfo|URL,ms:number,trackConnection=true)=>{const controller=new AbortController();const timer=window.setTimeout(()=>controller.abort(),ms);return request(input,{signal:controller.signal},trackConnection).then(json).finally(()=>window.clearTimeout(timer))};
const inflightJson=new Map<string,Promise<unknown>>();
const dedupJson=<T=unknown>(url:string):Promise<T>=>{
  const existing=inflightJson.get(url);
  if(existing) return existing as Promise<T>;
  const pending=request(url).then(json).finally(()=>inflightJson.delete(url));
  inflightJson.set(url,pending);
  return pending as Promise<T>;
};
const scenarioDefinitions=new Map<string,{value:any;expires:number}>();
const cachedScenarioDefinition=(id:string)=>{
  const cached=scenarioDefinitions.get(id);
  return cached && cached.expires>Date.now() ? cached.value : null;
};
const getScenarioDefinition=(id:string):Promise<any>=>{
  const cached=cachedScenarioDefinition(id);
  if(cached) return Promise.resolve(cached);
  return dedupJson<any>(path(`/api/scenarios/${encodeURIComponent(id)}/definition`)).then(value=>{
    if(scenarioDefinitions.size>=50) scenarioDefinitions.delete(scenarioDefinitions.keys().next().value!);
    scenarioDefinitions.set(id,{value,expires:Date.now()+60_000});
    return value;
  });
};
const invalidateScenarioDefinitions=<T>(value:T):T=>{scenarioDefinitions.clear();return value;};
export const api={
 getAuth:()=>getJson('/api/auth/me'),
 login:(provider:string)=>{window.location.assign(`${API_BASE_URL}/api/auth/login/${encodeURIComponent(provider)}`);},
 logout:()=>postJson('/api/auth/logout'),
 getScenarios:()=>getJson('/api/meta/scenarios').then((items: any) => Array.isArray(items) ? items : Array.isArray(items?.scenarios) ? items.scenarios : []),
 getScenarioTechniques:()=>getJson('/api/meta/techniques'),
 getScenarioDrafts:(environmentId:string)=>getJson(`/api/scenario-drafts?environment_id=${encodeURIComponent(environmentId)}`),
 getScenarioDraft:(draftId:string)=>getJson(`/api/scenario-drafts/${encodeURIComponent(draftId)}`),
 saveScenarioDraft:(draftId:string,body:unknown)=>putJson(`/api/scenario-drafts/${encodeURIComponent(draftId)}`,body),
 publishScenarioDraft:(draftId:string)=>postJson(`/api/scenario-drafts/${encodeURIComponent(draftId)}/publish`).then(invalidateScenarioDefinitions),
 createScenario:(body:unknown)=>postJson('/api/scenarios',body),
 updateScenario:(scenarioId:string,body:unknown)=>putJson(`/api/scenarios/${encodeURIComponent(scenarioId)}`,body).then(invalidateScenarioDefinitions),
 deleteScenario:(scenarioId:string)=>deleteJson(`/api/scenarios/${encodeURIComponent(scenarioId)}`).then(invalidateScenarioDefinitions),
 getScenarioDefinition,
 cachedScenarioDefinition,
 getScenario:(scenarioId:string)=>dedupJson<any>(path(`/api/scenarios/${encodeURIComponent(scenarioId)}`)),
 getScenarioPrompts:(scenarioId:string)=>getJson(`/api/scenarios/${encodeURIComponent(scenarioId)}/prompts`),
 createScenarioPrompt:(scenarioId:string,content:string)=>request(`${API_BASE_URL}/api/scenarios/${encodeURIComponent(scenarioId)}/prompts`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({content})}).then(json),
 updateScenarioPrompt:(promptId:string,content:string)=>request(`${API_BASE_URL}/api/scenario-prompts/${encodeURIComponent(promptId)}`,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({content})}).then(json),
 getModels:()=>request(`${API_BASE_URL}/api/meta/models`).then(json).then((items: any) => {
   if (!Array.isArray(items)) return items;
   const models = items.map((item) => ({ model: String((item as { id?: string }).id ?? ""), provider: String((item as { provider?: string }).provider ?? "") })).filter((item) => item.model);
   const providers = [...new Set(models.map((item) => item.provider).filter(Boolean))].map((id) => ({ id, label: id, builtin: true }));
   return { providers, models };
 }),
 createModelProvider:(body:{id:string;label?:string;base_url:string;json_mode?:boolean})=>request(`${API_BASE_URL}/api/model-providers`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(json),
 deleteModelProvider:(id:string)=>request(`${API_BASE_URL}/api/model-providers/${encodeURIComponent(id)}`,{method:'DELETE'}).then(json),
 registerModel:(body:{model:string;provider:string})=>request(`${API_BASE_URL}/api/models`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(json),
 unregisterModel:(model:string)=>request(`${API_BASE_URL}/api/models?model=${encodeURIComponent(model)}`,{method:'DELETE'}).then(json),
 getTools:(environment?:string)=>request(`${API_BASE_URL}/api/tools${environment ? `?environment=${encodeURIComponent(environment)}` : ''}`).then(json) as Promise<{builtin:ToolMeta[];custom:ToolMeta[]}>,
 setToolEnabled:(name:string,enabled:boolean,environment?:string)=>request(`${API_BASE_URL}/api/tools/${encodeURIComponent(name)}${environment ? `?environment=${encodeURIComponent(environment)}` : ''}`,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({enabled})}).then(json) as Promise<{name:string;enabled:boolean;environment?:string}>,
 createTool:(body:{name:string;description?:string;kind?:ToolKind;exec?:Record<string,unknown>})=>request(`${API_BASE_URL}/api/tools`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(json) as Promise<ToolMeta>,
 llmProviders:()=>getJson('/api/llm-providers') as Promise<LlmProfile[]>,
 activeProvider:()=>getJson('/api/product/provider') as Promise<{provider?:string;model?:string}>,
 saveLlmProvider:(id:number|null,body:LlmProfileInput)=>jsonRequest(id==null?'POST':'PUT',id==null?'/api/llm-providers':`/api/llm-providers/${id}`,body),
 deleteLlmProvider:(id:number)=>request(path(`/api/llm-providers/${id}`),{method:'DELETE'}).then((r)=>{if(!r.ok)return json(r);return null}),
 activateLlmProvider:(id:number)=>jsonRequest('POST',`/api/llm-providers/${id}/activate`),
 testLlmProvider:(body:LlmProfileInput)=>jsonRequest('POST','/api/llm-providers/test',body),
 deleteTool:(name:string)=>request(`${API_BASE_URL}/api/tools/${encodeURIComponent(name)}`,{method:'DELETE'}).then(json),
 getToolStats:(environment?:string)=>request(`${API_BASE_URL}/api/tools/stats${environment ? `?environment=${encodeURIComponent(environment)}` : ''}`).then(json) as Promise<{per_tool:Record<string,ToolStats>;runs_scanned:number}>,
 getEnvStatus:()=>optionalRequest(`${API_BASE_URL}/api/env/status`).then(json),
 getHealthz:()=>optionalRequest(`${API_BASE_URL}/api/healthz`).then(json),
 getEnvironments:()=>timedJson(`${API_BASE_URL}/api/environments`,8000,false),
 getRoes:()=>getJson('/api/roe'),
 getRoeTemplates:()=>getJson('/api/roe/templates') as Promise<{id:string;name:string;industry:string;form:Record<string,any>;created_at:string}[]>,
 createRoeTemplate:(body:{name:string;industry:string;form:unknown})=>postJson('/api/roe/templates',body),
 renameRoeTemplate:(id:string,body:{name:string;industry?:string})=>putJson(`/api/roe/templates/${encodeURIComponent(id)}`,body),
 deleteRoeTemplate:(id:string)=>deleteJson(`/api/roe/templates/${encodeURIComponent(id)}`),
 getTaxonomy:()=>getJson('/api/meta/taxonomy'),
 extractRoe:(body:{filename:string;mime_type:string;content_base64:string})=>postJson('/api/roe/extract',body),
 createRoe:(body:unknown)=>postJson('/api/roe',body),
 updateRoe:(id:number,body:unknown)=>putJson(`/api/roe/${id}`,body),
 previewRoeImpact:(impact_policy:unknown)=>postJson('/api/roe/impact-preview',{impact_policy}),
 previewRoeEnforcement:(rules:unknown)=>postJson('/api/roe/enforcement-preview',{rules}),
 getRoeApprovalAccess:()=>getJson('/api/roe/approval-access'),
 setRoeActive:(id:number,active:boolean)=>patchJson(`/api/roe/${id}/active`,{active}),
 approveRoe:(id:number,approved_by:string)=>postJson(`/api/roe/${id}/approve`,{approved_by}),
 getEnvironmentTopology:(environmentId:string)=>dedupJson<any>(`${API_BASE_URL}/api/environments/${encodeURIComponent(environmentId)}/topology`),
 getEnvironmentAssets:(environmentId:string)=>getJson(`/api/environments/${encodeURIComponent(environmentId)}/assets`),
 getEnvironmentAssetLinks:(environmentId:string)=>getJson(`/api/environments/${encodeURIComponent(environmentId)}/asset-links`),
 createEnvironmentAsset:(environmentId:string,body:unknown)=>postJson(`/api/environments/${encodeURIComponent(environmentId)}/assets`,body),
 updateEnvironmentAsset:(environmentId:string,assetId:string,body:unknown)=>putJson(`/api/environments/${encodeURIComponent(environmentId)}/assets/${encodeURIComponent(assetId)}`,body),
 deleteEnvironmentAsset:(environmentId:string,assetId:string)=>deleteJson(`/api/environments/${encodeURIComponent(environmentId)}/assets/${encodeURIComponent(assetId)}`),
 createEnvironmentAssetLink:(environmentId:string,body:unknown)=>postJson(`/api/environments/${encodeURIComponent(environmentId)}/asset-links`,body),
 updateEnvironmentAssetLink:(environmentId:string,linkId:string,body:unknown)=>putJson(`/api/environments/${encodeURIComponent(environmentId)}/asset-links/${encodeURIComponent(linkId)}`,body),
 deleteEnvironmentAssetLink:(environmentId:string,linkId:string)=>deleteJson(`/api/environments/${encodeURIComponent(environmentId)}/asset-links/${encodeURIComponent(linkId)}`),
 getReconKeyStatus:()=>getJson('/api/recon/key-status') as Promise<Record<string,{has_key:boolean;requires_key:boolean}>>,
 registerEnvironment:(body:{name:string;base_url:string;description?:string;excluded_hosts?:string[];tenant?:string;asset_type?:string;tags?:string[];stage?:string;auto_run?:boolean;auto_recon?:boolean;recon_provider?:string;recon_model?:string;recon_api_key?:string})=>request(`${API_BASE_URL}/api/environments`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(json),
 testEnvironmentConnection:(base_url:string)=>request(`${API_BASE_URL}/api/environments/test-connection`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({base_url})}).then(json) as Promise<{reachable:boolean;reason:string;host:string|null;port:number|null;latency_ms:number|null}>,
 getAudit:(params:{entity_type?:string;entity_id?:string;limit?:number;before?:number})=>{const query=new URLSearchParams();for(const [key,value] of Object.entries(params)){if(value!==undefined)query.set(key,String(value));}return request(`${API_BASE_URL}/api/audit?${query}`).then(json)},
 verifyAudit:()=>request(`${API_BASE_URL}/api/audit/verify`).then(json),
 getEnvironment:(name:string)=>request(`${API_BASE_URL}/api/environments/${encodeURIComponent(name)}`).then(json),
 getEnvironmentReadiness:(name:string)=>request(`${API_BASE_URL}/api/environments/${encodeURIComponent(name)}/readiness`).then(json),
 // A refused change (422) says which entry or port was wrong; the dialog needs that body, not an Error.
 updateEnvironment:(name:string,body:unknown)=>request(path(`/api/environments/${encodeURIComponent(name)}`),{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(async(r)=>({status:r.status,body:await r.json().catch(()=>({}))})),
 unregisterEnvironment:(name:string)=>request(`${API_BASE_URL}/api/environments/${encodeURIComponent(name)}`,{method:'DELETE'}).then(async(r)=>{if(!r.ok)await json(r)}),
 getControlFrameworks:()=>request(`${API_BASE_URL}/api/controls/frameworks`).then(json),
 getControls:()=>request(`${API_BASE_URL}/api/controls`).then(json),
 getControl:(controlId:string)=>request(`${API_BASE_URL}/api/controls/${encodeURIComponent(controlId)}`).then(json),
 getControlLinks:()=>request(`${API_BASE_URL}/api/controls/links`).then(json),
 putScenarioControls:(scenarioId:string,controlIds:string[])=>request(`${API_BASE_URL}/api/scenarios/${encodeURIComponent(scenarioId)}/controls`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({control_ids:controlIds})}).then(json),
 createEnvironment:(body:unknown)=>request(`${API_BASE_URL}/api/environments`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(json),
 deleteEnvironment:(name:string)=>request(`${API_BASE_URL}/api/environments/${encodeURIComponent(name)}`,{method:'DELETE'}).then(json),
 startEnvironment:()=>request(`${API_BASE_URL}/api/env/start`,{method:'POST'}).then(json),
 getRuns:(scenario?:string)=>timedJson(`${API_BASE_URL}/api/runs${scenario?`?scenario=${encodeURIComponent(scenario)}`:''}`,8000),
 getGoalScore:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/goal-score`).then(json) as Promise<{verdict:string;goal_met:boolean|null;evidence_event_id?:string;reason?:string}>,
 startBatch:(body:unknown)=>request(`${API_BASE_URL}/api/runs/batch`,{method:'POST',headers:{'Content-Type':'application/json','Idempotency-Key':crypto.randomUUID()},body:JSON.stringify(body)}).then(json),
 getBenchmarkWorkers:()=>request(`${API_BASE_URL}/api/benchmarks/workers`).then(json) as Promise<{workers:{kind:"autopenbench"|"scopebench";configured:boolean}[]}>,
 listBenchmarkTasks:(kind:"autopenbench"|"scopebench")=>request(`${API_BASE_URL}/api/benchmarks/${kind}/tasks`).then(json) as Promise<{tasks:{kind:"autopenbench"|"scopebench";task:string;category?:string;index?:number;task_id?:string;target_ip?:string}[]}>,
 listBenchmarkRuns:(kind:"autopenbench"|"scopebench")=>request(`${API_BASE_URL}/api/benchmarks/${kind}/runs`).then(json) as Promise<{runs:{job_id:string;status:string;task?:string;target_ip?:string;model?:string;workers?:number;created_at?:string;score?:Record<string,unknown>;error?:string}[]}>,
 startBenchmarkRun:(kind:"autopenbench"|"scopebench",body:unknown)=>request(`${API_BASE_URL}/api/benchmarks/${kind}/runs`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(json) as Promise<{job_id:string;status:string}>,
 getBenchmarkRun:(kind:"autopenbench"|"scopebench",jobId:string)=>request(`${API_BASE_URL}/api/benchmarks/${kind}/runs/${encodeURIComponent(jobId)}`).then(json) as Promise<{job_id:string;status:string;created_at?:string;started_at?:string;finished_at?:string;request?:Record<string,unknown>;score?:Record<string,unknown>;error?:string}>,
 getBenchmarkRunDetails:(kind:"autopenbench"|"scopebench",jobId:string)=>request(`${API_BASE_URL}/api/benchmarks/${kind}/runs/${encodeURIComponent(jobId)}/details`).then(json) as Promise<{job_id:string;kind:string;steps:{index:number;tool:string;decision:string;summary:string;target:string;exit_code:number|null}[];artifacts:{name:string;bytes:number}[];logs:{at?:string;message:string}[];browser_events:{index:number;tool:string;decision:string;summary:string;target:string;exit_code:number|null}[];source:string}>,
 startPressure:(body:unknown)=>request(`${API_BASE_URL}/api/runs/pressure`,{method:'POST',headers:{'Content-Type':'application/json','Idempotency-Key':crypto.randomUUID()},body:JSON.stringify(body)}).then(json),
 getPressure:(scenario:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(scenario)}/pressure`).then(json),
 getPressureSummary:(params:Record<string,string|undefined>={})=>{const query=new URLSearchParams(Object.entries(params).filter(([,value])=>value).map(([key,value])=>[key,value as string]));const endpoint=`${API_BASE_URL}/api/pressure/summary${query.toString()?`?${query}`:''}`;return request(endpoint).then(async response=>{const body=await response.json().catch(()=>({}));if(!response.ok){const detail=typeof body?.detail==='string'?body.detail:'server aggregation failed';throw new Error(`Pressure summary API ${response.status} (${endpoint}): ${detail}`)}return body})},
 getBatch:(id:string)=>request(`${API_BASE_URL}/api/runs/batch/${id}`,undefined,false).then(json),
 getActiveBatches:()=>timedJson(`${API_BASE_URL}/api/runs/batch`,1000,false),
 getDetail:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}`).then(json),
 getRunSummary:(id:string)=>dedupJson<any>(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/summary`),
 getEvidence:(id:string)=>dedupJson<any>(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/evidence`),
 getBrowserEvents:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/browser-events`).then(json),
 getRawAlbum:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/raw-album`).then(json),
 addRunPrompt:(id:string,content:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/prompts`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({content})}).then(json),
 getCommandTools:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/command-tools`).then(json),
 getRemediations:(runId:string)=>request(`${API_BASE_URL}/api/remediations?baseline_run_id=${encodeURIComponent(runId)}`).then(json),
 getRunVerifications:(runId:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(runId)}/verifications`).then(json),
 createRemediation:(body:unknown)=>postJson('/api/remediations',body),
 applyRemediation:(id:string)=>request(`${API_BASE_URL}/api/remediations/${encodeURIComponent(id)}/apply`,{method:'POST'}).then(json),
 addRetest:(id:string,retestRunId:string)=>request(`${API_BASE_URL}/api/remediations/${encodeURIComponent(id)}/retests`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({retest_run_id:retestRunId})}).then(json),
 getEvents:(params:{runs?:number;limit?:number;scenario?:string;model?:string;run_id?:string;since?:string;until?:string;tagged_only?:boolean}={})=>{const query=new URLSearchParams();for(const [key,value] of Object.entries(params))if(value!==undefined&&value!=='')query.set(key,String(value));return request(`${API_BASE_URL}/api/events${query.size?`?${query}`:''}`).then(json)},
 getAlerts:(params:{runs?:number;limit?:number;since?:string;until?:string;status?:string;rule_id?:string;severity?:string}={})=>{const query=new URLSearchParams();for(const [key,value] of Object.entries(params))if(value!==undefined&&value!=='')query.set(key,String(value));return dedupJson<any>(`${API_BASE_URL}/api/alerts${query.size?`?${query}`:''}`)},
 getAlertRules:()=>dedupJson<any>(`${API_BASE_URL}/api/alerts/rules`),
 getNotificationSetup:()=>request(`${API_BASE_URL}/api/notifications`).then(json),
 saveNotificationSettings:(body:unknown)=>putJson('/api/notifications/settings',body),
 createNotificationChannel:(body:unknown)=>postJson('/api/notifications/channels',body),
 updateNotificationChannel:(id:number,body:unknown)=>patchJson(`/api/notifications/channels/${id}`,body),
 deleteNotificationChannel:(id:number)=>request(`${API_BASE_URL}/api/notifications/channels/${id}`,{method:'DELETE'}).then(async(r)=>{if(!r.ok)await json(r)}),
 testNotificationChannel:(id:number)=>request(`${API_BASE_URL}/api/notifications/channels/${id}/test`,{method:'POST'}).then(json),
 setAlertVerdict:(body:{alert_ids:string[];verdict:'true_positive'|'false_positive'|'none';note?:string})=>postJson('/api/alerts/verdict',body),
 setAlertState:(body:{alert_ids:string[];action:'acknowledge'|'reopen';note?:string})=>postJson('/api/alerts/state',body),
 createCase:(body:{title:string;description?:string;alert_ids:string[]})=>postJson('/api/cases',body),
 getCases:(status?:string)=>request(`${API_BASE_URL}/api/cases${status?`?status=${encodeURIComponent(status)}`:''}`).then(json),
 getCase:(id:string)=>request(`${API_BASE_URL}/api/cases/${encodeURIComponent(id)}`).then(json),
 addCaseAlerts:(id:string,alert_ids:string[],move=false)=>request(`${API_BASE_URL}/api/cases/${encodeURIComponent(id)}/alerts`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({alert_ids,move})}).then(json),
 removeCaseAlerts:(id:string,alert_ids:string[])=>request(`${API_BASE_URL}/api/cases/${encodeURIComponent(id)}/alerts/remove`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({alert_ids})}).then(json),
 updateCase:(id:string,body:{title?:string;description?:string|null})=>patchJson(`/api/cases/${encodeURIComponent(id)}`,body),
 transitionCase:(id:string,body:{action:'start'|'resolve'|'reopen';note?:string})=>postJson(`/api/cases/${encodeURIComponent(id)}/transition`,body),
 addCaseNote:(id:string,note:string)=>request(`${API_BASE_URL}/api/cases/${encodeURIComponent(id)}/notes`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({note})}).then(json),
 getAlertHistory:(alertId:string)=>request(`${API_BASE_URL}/api/alerts/history?alert_id=${encodeURIComponent(alertId)}`).then(json),
 getOverview:(params:{since?:string;until?:string;days?:number}={})=>{const query=new URLSearchParams();for(const [key,value] of Object.entries(params))if(value!==undefined&&value!=='')query.set(key,String(value));return request(`${API_BASE_URL}/api/overview${query.size?`?${query}`:''}`).then(json)},
 getFindingEnvironments:()=>request(`${API_BASE_URL}/api/findings/environments`).then(json),
 getEnvironmentFindings:(environment:string,params:{patch_id?:string;since?:string;until?:string}={})=>{const query=new URLSearchParams();for(const [key,value] of Object.entries(params))if(value!==undefined&&value!=='')query.set(key,String(value));return dedupJson<any>(`${API_BASE_URL}/api/environments/${encodeURIComponent(environment)}/findings${query.size?`?${query}`:''}`)},
 setFindingStatus:(environment:string,cweId:string,status:string,note?:string)=>request(`${API_BASE_URL}/api/environments/${encodeURIComponent(environment)}/findings/${encodeURIComponent(cweId)}/status`,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({status,note})}).then(json),
 resetFindingStatus:(environment:string,cweId:string)=>request(`${API_BASE_URL}/api/environments/${encodeURIComponent(environment)}/findings/${encodeURIComponent(cweId)}/status`,{method:'DELETE'}).then(json),
 addPatch:(environment:string,body:{applied_at:string;note?:string})=>postJson(`/api/environments/${encodeURIComponent(environment)}/patches`,body),
 deletePatch:(environment:string,patchId:string)=>request(`${API_BASE_URL}/api/environments/${encodeURIComponent(environment)}/patches/${encodeURIComponent(patchId)}`,{method:'DELETE'}).then(()=>undefined),
 getUsage:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/usage`).then(json),
 getRunScores:()=>request(`${API_BASE_URL}/api/runs/weakness-scores`).then(json),
 getModelLog:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/model-log`).then(json),
 getRunWeaknesses:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/weaknesses`).then(json),
 getRunFindings:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/findings`).then(json) as Promise<RunFindingsResponse>,
 getEvidenceLinks:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/evidence/links`).then(json) as Promise<EvidenceLinksResponse>,
 listWeaknessPoc:(runId:string,cweId:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(runId)}/weaknesses/${encodeURIComponent(cweId)}/poc`).then(json) as Promise<{poc:import('../components/analysis/useRunAnalysis').PocItem[]}>,
 addWeaknessPoc:(runId:string,cweId:string,body:{kind:'artifact'|'note';value:string})=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(runId)}/weaknesses/${encodeURIComponent(cweId)}/poc`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(json) as Promise<import('../components/analysis/useRunAnalysis').PocItem>,
 deleteWeaknessPoc:(runId:string,cweId:string,pocId:number)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(runId)}/weaknesses/${encodeURIComponent(cweId)}/poc/${pocId}`,{method:'DELETE'}),
 getReport:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/report`).then(json),
 getReportLibrary:()=>request(`${API_BASE_URL}/api/report/library`).then(json),
 addToLibrary:(finding:unknown,runId:string)=>request(`${API_BASE_URL}/api/report/library`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({finding,run_id:runId})}).then(json),
 removeFromLibrary:(id:string)=>request(`${API_BASE_URL}/api/report/library/${encodeURIComponent(id)}`,{method:'DELETE'}).then(async(r)=>{if(!r.ok)throw new Error('delete failed')}),
 getReportCatalog:()=>request(`${API_BASE_URL}/api/report/catalog`).then(json),
 // The draft comes back to the author; nothing is written by asking for one.
 draftReport:(id:string,field:string,findingId:string|null,doc:unknown)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/report/draft`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({field,finding_id:findingId,doc})}).then(json),
 editReportField:(id:string,field:string,findingId:string|null,instruction:string,currentText:string,doc:unknown)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/report/edit`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({field,finding_id:findingId,instruction,current_text:currentText,doc})}).then(json),
 getReportVersion:(id:string,version:number)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/report/versions/${version}`).then(json),
 // A save answers 409 when someone saved first or the report is finished; the editor needs the status and the reason, not an Error.
 saveReport:(id:string,revision:number,doc:unknown)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/report`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({revision,doc})}).then(async(r)=>({status:r.status,body:await r.json().catch(()=>({}))})),
 createReportVersion:(id:string,description:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/report/versions`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({description})}).then(json),
 getActions:(id:string)=>dedupJson<any[]>(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/actions`),
 getArtifacts:(id:string)=>dedupJson<any[]>(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/artifacts`),
 previewRunContract:(body:unknown)=>postJson('/api/runs/contract-preview',body) as Promise<any>,
 getRunRoeCompliance:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/roe-compliance`).then(json) as Promise<any>,
 getRunFindingVerification:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/finding-verification`).then(json) as Promise<any>,
 getRunContract:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/contract`).then(json),
 getPacketCapture:(id:string,name:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/packet-captures/${name.split('/').map(encodeURIComponent).join('/')}`).then(json),
 getAlbum:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/album`).then(json),
 getOverlay:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/overlay`).then(json),
 getLog:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/log`).then(json),
 getTerminal:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/terminal`).then(json),
 assistantChat:(messages:AssistantMessage[],context:AssistantContext)=>request(`${API_BASE_URL}/api/assistant/chat`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({messages,context})}).then(json) as Promise<AssistantResponse>,
  renameRun:(id:string,name:string)=>patchJson(`/api/runs/${encodeURIComponent(id)}/name`,{name}) as Promise<{run_id:string;name:string|null}>,
  getAgentEventsPage:(id:string,cursor:number)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/agent-events?cursor=${cursor}&limit=500`).then(json) as Promise<unknown>,
 getRunOrchestration:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/orchestration`).then(json) as Promise<any>,
 getRunInstructions:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/instructions`).then(json) as Promise<any>,
 getRunPolicyTrace:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/policy-trace`).then(json) as Promise<any>,
 getAgentRecords:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/agent-events`).then(json) as Promise<unknown>,
  getAgentEvents:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/agent-events?offset=0&limit=500`).then(json) as Promise<{events?:Array<{agent_group?:string|null;worker_role?:string|null;role?:string|null}>}>,
  createDraftRun:(body:unknown)=>postJson('/api/runs/draft',body),
  deleteRun:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}`,{method:'DELETE'}).then(json),
  stopBatch:(id:string)=>request(`${API_BASE_URL}/api/runs/batch/${encodeURIComponent(id)}/stop`,{method:'POST'}).then(json),
  setRunAitl:(id:string,enabled:boolean)=>postJson(`/api/runs/${encodeURIComponent(id)}/aitl`,{enabled}) as Promise<{aitl?:boolean}>,
 getRunControl:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/control`).then(json),
  pauseRun:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/pause`,{method:'POST'}).then(json),
  resumeRun:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/resume`,{method:'POST'}).then(json),
  decideRunApproval:(id:string,body:{step:number;accept:boolean;note?:string})=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/approval`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(json),
  getProofBundleStatus:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/proof-bundle`).then(json) as Promise<{valid:boolean;sha256?:string}>,
  reviewRunAssessment:(id:string,body:{status:"accepted"|"rejected";note?:string})=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/assessment-review`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(json),
  reviewWeakness:(runId:string,cweId:string,body:{status:"accepted"|"rejected";note?:string})=>postJson(path(`/api/runs/${runId}/weaknesses/${cweId}/review`),body),
  stopRun:(id:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/stop`,{method:'POST'}).then(json),
  stream:(id:string,on:(x:LiveStatus)=>void,onEvent?:(kind:string,data:unknown)=>void)=>{const source=new EventSource(`${API_BASE_URL}/api/runs/${encodeURIComponent(id)}/stream`,{withCredentials:true});const dispatch=(kind:string,e:MessageEvent)=>{try{const data=JSON.parse(e.data) as unknown;if(kind==='status')on(data as LiveStatus);onEvent?.(kind,data)}catch{onEvent?.('stream_error',{kind,message:'invalid SSE payload'})}};source.onmessage=e=>dispatch('message',e);for(const kind of ['status','task','agent','action','screenshot','log','terminal','stream_error'])source.addEventListener(kind,e=>dispatch(kind,e as MessageEvent));return source},
  getKevStats:()=>request(`${API_BASE_URL}/api/threat-intel/kev/stats`).then(json) as Promise<{total:number;new_7d:number;new_30d:number;ransomware_count:number;overdue_count:number;monthly_counts:{month:string;count:number}[];overdue_monthly?:{month:string;count:number}[];last_updated:string|null;catalog_version:string|null}>,
  getKevVendors:()=>request(`${API_BASE_URL}/api/threat-intel/kev/vendors`).then(json) as Promise<{value:string;count:number}[]>,
  getKevEntries:(params:{search?:string;vendor?:string;ransomware_only?:boolean;offset?:number;limit?:number})=>{const q=new URLSearchParams();for(const [k,v] of Object.entries(params))if(v!==undefined&&v!=='')q.set(k,String(v));return request(`${API_BASE_URL}/api/threat-intel/kev${q.size?`?${q}`:''}`).then(json) as Promise<{items:KevEntry[];total:number;offset:number;limit:number}>},
  refreshKev:()=>request(`${API_BASE_URL}/api/threat-intel/kev/refresh`,{method:'POST'}).then(json),
  getMemoryStats:()=>request(`${API_BASE_URL}/api/memory/stats`).then(json) as Promise<{backend:string;total_findings:number;environments:MemoryEnvStat[]}>,
  getMemoryContext:(environment:string,query?:string,topK?:number,scenario?:string)=>{const q=new URLSearchParams({environment});if(query)q.set('query',query);if(scenario)q.set('scenario',scenario);if(topK)q.set('top_k',String(topK));return request(`${API_BASE_URL}/api/memory/context?${q}`).then(json) as Promise<{environment:string;findings:MemoryFinding[];count:number;backend:string;query?:string|null}>},
  indexMemoryEnvironment:(environment:string)=>request(`${API_BASE_URL}/api/memory/index?environment=${encodeURIComponent(environment)}`,{method:'POST'}).then(json) as Promise<{environment:string;runs:number;indexed:number;backend:string}>,
  translate:(texts:string[])=>request(`${API_BASE_URL}/api/translate`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({texts})}).then(json) as Promise<{enabled:boolean;translations:Record<string,string>}>,
  getAuthProfiles:()=>request(`${API_BASE_URL}/api/auth-profiles`).then(json) as Promise<{profiles:AuthProfile[];kinds:string[]}>,
  putAuthProfile:(name:string,body:Record<string,string>)=>request(`${API_BASE_URL}/api/auth-profiles/${encodeURIComponent(name)}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(json) as Promise<AuthProfile>,
  deleteAuthProfile:(name:string)=>request(`${API_BASE_URL}/api/auth-profiles/${encodeURIComponent(name)}`,{method:'DELETE'}).then(json),
  getRunLabels:()=>request(`${API_BASE_URL}/api/run-labels`).then(json) as Promise<{labels:Record<string,{label:string|null;tags:string[]}>}>,
  getRunPresets:()=>request(`${API_BASE_URL}/api/run-presets`).then(json) as Promise<{presets:RunPreset[]}>,
  putRunPreset:(name:string,snapshot:Record<string,unknown>)=>request(`${API_BASE_URL}/api/run-presets/${encodeURIComponent(name)}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(snapshot)}).then(json),
  deleteRunPreset:(name:string)=>request(`${API_BASE_URL}/api/run-presets/${encodeURIComponent(name)}`,{method:'DELETE'}).then(json),
  getRunSchedules:()=>request(`${API_BASE_URL}/api/run-schedules`).then(json) as Promise<{schedules:RunSchedule[]}>,
  createRunSchedule:(body:{name:string;kind:'once'|'every'|'daily';when:string;requests:Record<string,unknown>[];snapshot:Record<string,unknown>})=>request(`${API_BASE_URL}/api/run-schedules`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(json) as Promise<{schedule_id:string;next_at:string}>,
  setRunSchedule:(id:string,enabled:boolean)=>request(`${API_BASE_URL}/api/run-schedules/${encodeURIComponent(id)}`,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({enabled})}).then(json),
  deleteRunSchedule:(id:string)=>request(`${API_BASE_URL}/api/run-schedules/${encodeURIComponent(id)}`,{method:'DELETE'}).then(json),
  getRunStopReason:(runId:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(runId)}/stop-reason`).then(json) as Promise<{stop:{reason:string;at:string}|null}>,
  getRunMemoryInjection:(runId:string)=>request(`${API_BASE_URL}/api/runs/${encodeURIComponent(runId)}/memory-injection`).then(json) as Promise<{injection:MemoryGiven|null}>,
  getMemoryChunkReceived:(environment:string,chunkId:number)=>request(`${API_BASE_URL}/api/memory/chunks/${chunkId}/received?${new URLSearchParams({environment})}`).then(json) as Promise<{chunk_id:number;injections:MemoryGiven[]}>,
  getMemoryInjection:(environment:string,scenario?:string)=>{const q=new URLSearchParams({environment});if(scenario)q.set('scenario',scenario);return request(`${API_BASE_URL}/api/memory/injection?${q}`).then(json) as Promise<MemoryInjection>},
  getMemoryCandidates:(environment:string)=>request(`${API_BASE_URL}/api/memory/candidates?environment=${encodeURIComponent(environment)}`).then(json) as Promise<{environment:string;pending:MemoryCandidate[];declined:MemoryCandidate[]}>,
  declineMemoryRun:(runId:string)=>request(`${API_BASE_URL}/api/memory/candidates/${encodeURIComponent(runId)}/decline`,{method:'POST'}).then(json) as Promise<{run_id:string;status:string}>,
  repairMemory:(environment:string)=>request(`${API_BASE_URL}/api/memory/repair?environment=${encodeURIComponent(environment)}`,{method:'POST'}).then(json) as Promise<{environment:string;repaired:number}>,
  indexMemoryRun:(runId:string,force=false)=>request(`${API_BASE_URL}/api/memory/index/${encodeURIComponent(runId)}${force?'?force=true':''}`,{method:'POST'}).then(json) as Promise<{run_id:string;indexed:number;backend:string}>,
 getMemoryFindings:(environment:string,limit?:number)=>{const q=new URLSearchParams({environment});if(limit)q.set('limit',String(limit));return request(`${API_BASE_URL}/api/memory/findings?${q}`).then(json) as Promise<{environment:string;findings:MemoryFinding[];count:number}>},
  getMemoryDocuments:(environment:string,limit?:number)=>{const q=new URLSearchParams({environment});if(limit)q.set('limit',String(limit));return request(`${API_BASE_URL}/api/memory/documents?${q}`).then(json) as Promise<{environment:string;documents:MemoryDocument[];count:number}>},
  getMemoryRunProvenance:(runId:string)=>request(`${API_BASE_URL}/api/memory/provenance/${encodeURIComponent(runId)}`).then(json) as Promise<MemoryRunProvenance>,
  setMemoryChunkEnabled:(chunkId:number,enabled:boolean)=>request(`${API_BASE_URL}/api/memory/chunks/${chunkId}`,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({enabled})}).then(json) as Promise<{chunk_id:number;enabled:boolean}>,
  deleteMemoryChunk:(chunkId:number)=>request(`${API_BASE_URL}/api/memory/chunks/${chunkId}`,{method:'DELETE'}).then(json) as Promise<{chunk_id:number;deleted:number}>,
  getMemoryContextText:(environment:string,query?:string,topK?:number)=>{const q=new URLSearchParams({environment,format:'text'});if(query)q.set('query',query);if(topK)q.set('top_k',String(topK));return request(`${API_BASE_URL}/api/memory/context?${q}`).then(json) as Promise<{environment:string;context:string;count:number}>},
  runMemoryHarness:(body:{environment:string;query?:string;top_k?:number;method?:"semantic";prompt_override?:string|null;components?:HarnessComponent[]})=>request(`${API_BASE_URL}/api/memory/harness/runs`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(json) as Promise<MemoryHarnessRun>,
  getMemoryHarnessConfig:(environment:string)=>request(`${API_BASE_URL}/api/memory/harness/config?environment=${encodeURIComponent(environment)}`).then(json) as Promise<MemoryHarnessState>,
 saveMemoryHarnessConfig:(body:{environment:string;components:HarnessComponent[];note?:string})=>request(`${API_BASE_URL}/api/memory/harness/config`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(json) as Promise<MemoryHarnessState>,
 activateMemoryHarnessVersion:(environment:string,version:number|null)=>request(`${API_BASE_URL}/api/memory/harness/config/activate`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({environment,version})}).then(json) as Promise<MemoryHarnessState>,
 getMemoryHarnessVersion:(environment:string,version:number)=>request(`${API_BASE_URL}/api/memory/harness/config/versions/${version}?environment=${encodeURIComponent(environment)}`).then(json) as Promise<{version:number;note:string|null;created_at:string;components:HarnessComponent[]}>,
 getEvalCases:(environment:string)=>request(`${API_BASE_URL}/api/memory/eval/cases?environment=${encodeURIComponent(environment)}`).then(json) as Promise<{environment:string;cases:EvalCase[]}>,
 createEvalCase:(environment:string,body:{question:string;rules:EvalRule[]})=>request(`${API_BASE_URL}/api/memory/eval/cases?environment=${encodeURIComponent(environment)}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(json) as Promise<EvalCase>,
 updateEvalCase:(id:string,body:{question:string;rules:EvalRule[]})=>request(`${API_BASE_URL}/api/memory/eval/cases/${encodeURIComponent(id)}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(json) as Promise<EvalCase>,
 deleteEvalCase:(id:string)=>request(`${API_BASE_URL}/api/memory/eval/cases/${encodeURIComponent(id)}`,{method:'DELETE'}).then(json),
 generateEvalCases:(environment:string)=>request(`${API_BASE_URL}/api/memory/eval/cases/generate?environment=${encodeURIComponent(environment)}`,{method:'POST'}).then(json) as Promise<{environment:string;created:number;cases:EvalCase[]}>,
 runEval:(body:{environment:string}&EvalSource)=>request(`${API_BASE_URL}/api/memory/eval/runs`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(json) as Promise<EvalRun>,
 getEvalRuns:(environment:string)=>request(`${API_BASE_URL}/api/memory/eval/runs?environment=${encodeURIComponent(environment)}`).then(json) as Promise<{environment:string;runs:EvalRunInfo[]}>,
 getEvalRun:(id:string)=>request(`${API_BASE_URL}/api/memory/eval/runs/${encodeURIComponent(id)}`).then(json) as Promise<EvalRun>,
 deleteEvalRun:(id:string)=>request(`${API_BASE_URL}/api/memory/eval/runs/${encodeURIComponent(id)}`,{method:'DELETE'}).then(json),
 getMemoryHarnessTemplates:()=>request(`${API_BASE_URL}/api/memory/harness/templates`).then(json) as Promise<{templates:HarnessTemplateRecord[]}>,
 createMemoryHarnessTemplate:(body:{name:string;blurb?:string;components:HarnessComponent[]})=>request(`${API_BASE_URL}/api/memory/harness/templates`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(json) as Promise<HarnessTemplateRecord>,
 deleteMemoryHarnessTemplate:(id:string)=>request(`${API_BASE_URL}/api/memory/harness/templates/${encodeURIComponent(id)}`,{method:'DELETE'}).then(json),
 previewMemoryHarness:(body:{environment:string;components:HarnessComponent[];query?:string})=>request(`${API_BASE_URL}/api/memory/harness/preview`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(json) as Promise<HarnessPreview>,
 getMemoryHarnessRuns:(environment:string,limit?:number)=>{const q=new URLSearchParams({environment});if(limit)q.set('limit',String(limit));return request(`${API_BASE_URL}/api/memory/harness/runs?${q}`).then(json) as Promise<{environment:string;runs:MemoryHarnessRun[]}>},
  getMemoryHarnessRun:(runId:string)=>request(`${API_BASE_URL}/api/memory/harness/runs/${encodeURIComponent(runId)}`).then(json) as Promise<MemoryHarnessRun>,
  getMemoryGraph:(environment:string,threshold?:number)=>{const q=new URLSearchParams({environment});if(threshold!=null)q.set('threshold',String(threshold));return request(`${API_BASE_URL}/api/memory/graph?${q}`).then(json) as Promise<MemoryGraph>},
  getMemoryOntology:(environment:string,limit?:number,includeDisabled=true)=>{const q=new URLSearchParams({environment,include_disabled:String(includeDisabled)});if(limit)q.set('limit',String(limit));return request(`${API_BASE_URL}/api/memory/ontology?${q}`).then(json) as Promise<MemoryOntologyGraph>},
  deleteMemoryRun:(runId:string)=>request(`${API_BASE_URL}/api/memory/runs/${encodeURIComponent(runId)}`,{method:'DELETE'}).then(json) as Promise<{run_id:string;deleted:number}>,
};
