import assert from "node:assert/strict";
import { COMMON_INDUSTRIES, industryKey } from "./industry.ts";

const cases = {
  이커머스: "commerce", "온라인 쇼핑몰": "commerce", "E-commerce": "commerce", "Retail": "commerce",
  금융: "finance", "시중은행": "finance", "보험사": "finance", "Fintech": "finance",
  "제조·OT": "manufacturing", 스마트팩토리: "manufacturing", "OT 설비": "manufacturing", Manufacturing: "manufacturing",
  의료: "health", 병원: "health", Healthcare: "health",
  공공: "public", 행정기관: "public", Government: "public",
  교육: "education", 대학: "education",
  항공: "travel", 호텔: "travel",
  물류: "logistics", 택배: "logistics",
  "게임·미디어": "game",
  통신: "telecom",
  에너지: "energy", 발전소: "energy",
};
for (const [name, key] of Object.entries(cases)) assert.equal(industryKey(name), key, name);

assert.equal(industryKey(""), "other");
assert.equal(industryKey(undefined), "other");
assert.equal(industryKey("우주 항법"), "other", "a name nothing matches still gets one");
assert.equal(industryKey("  금융  "), "finance", "spaces do not matter");
for (const { key, name } of COMMON_INDUSTRIES) assert.equal(industryKey(name), key, `the quick pick ${name} names its own industry`);
console.log("roe industry tests passed");
