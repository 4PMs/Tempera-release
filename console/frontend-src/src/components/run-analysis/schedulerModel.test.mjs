import assert from "node:assert/strict";
import { clock, modelUse, progressEvents } from "./schedulerModel.ts";

const same = (text) => text;
assert.equal(clock("2026-12-01T00:00:01.000+00:00"), "2026-12-01 00:00:01.000Z");
assert.equal(clock(null), "—");
assert.equal(modelUse({ model: false }, same), "없음(결정론적)");
assert.equal(modelUse({ model: true, calls: 3 }, same), "{n}회".replace("{n}", "3"));
assert.equal(modelUse({ model: "constraint self-check only", calls: 1 }, same), "실행 전 제약 확인에만 사용 · 1회");
assert.deepEqual(progressEvents([{ event: "replan_requested" }, { event: "stalled", ever_progressed: true }, { event: "x" }], same),
  ["새 관측·Coverage·증적 없음 → 제한적 재계획 요청", "재계획 후에도 진전 없음 → 종료(부분 완료)", "x"]);
assert.deepEqual(progressEvents(undefined, same), []);
console.log("scheduler model tests passed");
