import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const client = await readFile(new URL("./client.ts", import.meta.url), "utf8");
const reportData = await readFile(new URL("../components/report/useReport.ts", import.meta.url), "utf8");
const runConfig = await readFile(new URL("../components/run-start/useRunForm.ts", import.meta.url), "utf8");

assert.match(client, /getBrowserEvents:\(id:string\)=>request\(`\$\{API_BASE_URL\}\/api\/runs\/\$\{encodeURIComponent\(id\)\}\/browser-events`\)/);
assert.match(client, /getRawAlbum:\(id:string\)=>request\(`\$\{API_BASE_URL\}\/api\/runs\/\$\{encodeURIComponent\(id\)\}\/raw-album`\)/);
assert.match(reportData, /api\.getReport\(runId\)/);
assert.match(reportData, /api\.saveReport\(runId, revision, doc\)/);
assert.doesNotMatch(reportData, /fetch\(/);
assert.doesNotMatch(runConfig, /http:\/\/127\.0\.0\.1:3001/);
assert.doesNotMatch(runConfig, /10\.10\.10\.100:3000/);

assert.match(client, /const postJson=\(value:string,body\?:unknown\)=>jsonRequest\('POST',value,body\);/);
assert.match(client, /createRemediation:\(body:unknown\)=>postJson\('\/api\/remediations',body\)/);
assert.match(client, /addRetest:\(id:string,retestRunId:string\)=>.*body:JSON\.stringify\(\{retest_run_id:retestRunId\}\)/);

assert.match(client, /getEvents:\(params:\{[^}]*\}=\{\}\)=>.*\/api\/events/s);

console.log("API client contract tests passed");

assert.match(client, /response\.status===401&&!isAuthCall\(input\)\)window\.dispatchEvent\(new Event\(AUTH_EXPIRED_EVENT\)\)/);
assert.match(client, /login:\(provider:string\)=>/);
