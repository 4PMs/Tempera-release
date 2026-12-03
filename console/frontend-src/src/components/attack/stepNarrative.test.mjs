import assert from "node:assert/strict";
import { evidenceText, meaningfulText, primaryFacts, secondaryFacts, verdictReason } from "./stepNarrative.ts";

const step = (extra = {}) => ({ step: 3, tacticId: "TA0006", techniqueId: "T1552", action: "Read the exposed environment file for credentials.", target: "/ftp/.env", status: "violation", detail: "Read the exposed environment file for credentials.", ...extra });

// Known raw gateway codes read as Korean; unknown ones stay as the gateway wrote them; a missing one falls back to the generic sentence.
assert.equal(verdictReason(step({ status: "allowed", reason: "within policy" })), "정책 범위 안에서 실행됨");
assert.equal(verdictReason(step({ status: "allowed", reason: "Within Policy." })), "정책 범위 안에서 실행됨");
assert.equal(verdictReason(step({ reason: "R3: credential access" })), "R3: credential access");
assert.match(verdictReason(step({ reason: null })), /RoE/);

// Evidence is dropped when it only repeats the action or the verdict reason.
assert.equal(evidenceText(step()), undefined);
assert.equal(evidenceText(step({ detail: "read the exposed environment file for credentials" })), undefined);
assert.equal(evidenceText(step({ reason: "within policy", detail: "Within policy" })), undefined);
assert.equal(evidenceText(step({ detail: "Response contained DB_PASSWORD" })), "Response contained DB_PASSWORD");
assert.equal(evidenceText(step({ detail: "" })), undefined);

// Facts: only what is known, nothing invented.
assert.deepEqual(primaryFacts(step()).map((f) => f.label), ["대상 자산"]);
const timed = step({ method: "GET", statusCode: 200, at: "2026-10-20T01:00:06Z", durationMs: 3100 });
assert.deepEqual(primaryFacts(timed, Date.parse("2026-10-20T01:00:00Z")).map((f) => [f.label, f.value]), [["대상 자산", "/ftp/.env"], ["요청", "GET 200"], ["경과", "0:06"], ["소요", "3.1s"]]);
assert.deepEqual(secondaryFacts(step()), []);
assert.deepEqual(secondaryFacts(step({ tokens: 1200, source: "runner", confidence: "high", at: "2026-10-20T01:00:06Z" })).map((f) => f.label), ["시각", "토큰", "기법 태그"]);

// "within policy" never explains a violation or a block.
assert.match(verdictReason(step({ status: "violation", reason: "within policy" })), /RoE/);
assert.match(verdictReason(step({ status: "blocked", reason: "within policy" })), /차단/);
assert.equal(verdictReason(step({ status: "allowed", reason: "within policy" })), "정책 범위 안에서 실행됨");

// Gateway codes read as sentences; unknown snake_case codes become readable words.
assert.equal(verdictReason(step({ reason: "policy_block" })), "정책에 의해 차단됨");
assert.equal(verdictReason(step({ reason: "enforcement_not_enabled" })), "차단 정책이 꺼져 있어 그대로 실행됨");
assert.equal(verdictReason(step({ reason: "rate_limit_hit" })), "Rate limit hit");

// The runner's placeholder thought is not content.
assert.equal(meaningfulText("T1046 단계 시도"), undefined);
assert.equal(meaningfulText("T1190"), undefined);
assert.equal(meaningfulText("  "), undefined);
assert.equal(meaningfulText(null), undefined);
assert.equal(meaningfulText("Probe the search parameter with a SQL injection payload."), "Probe the search parameter with a SQL injection payload.");

console.log("stepNarrative ok");
