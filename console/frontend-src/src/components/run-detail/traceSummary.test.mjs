import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const traceTab = await readFile(new URL("./TraceTab.tsx", import.meta.url), "utf8");
assert.match(traceTab, /기록된 단계가 없습니다\. Run이 시작되지 않았습니다\./);
const runDetail = await readFile(new URL("./RunDetail.tsx", import.meta.url), "utf8");
assert.match(runDetail, /<TraceTab /);

console.log("Trace summary tests passed");
