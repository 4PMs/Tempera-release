import assert from "node:assert/strict";
import { connectionProblem, newRouteStep } from "./routeConnection.ts";

const links = [
  { id: "patient-portal", from_asset_id: "patient", to_asset_id: "portal", label: "웹 접속" },
  { id: "portal-gateway", from_asset_id: "portal", to_asset_id: "gateway", label: "API 요청" },
  { id: "gateway-appointments", from_asset_id: "gateway", to_asset_id: "appointment-api", label: "예약 요청" },
];
const steps = [
  { id: "first", from_asset_id: "patient", to_asset_id: "portal", name: "환자 포털 접근" },
  { id: "second", from_asset_id: "portal", to_asset_id: "gateway", name: "API 게이트웨이 경유" },
];

assert.equal(connectionProblem("gateway", "appointment-api", links, steps), null);
const added = newRouteStep("gateway", "appointment-api", (id) => ({ gateway: "API 게이트웨이", "appointment-api": "예약 API" })[id], "third");
const nextSteps = [...steps, added];
assert.equal(nextSteps.length, 3);
assert.deepEqual([nextSteps[2].from_asset_id, nextSteps[2].to_asset_id], ["gateway", "appointment-api"]);
assert.equal(nextSteps[2].name, "API 게이트웨이 → 예약 API");
assert.equal(nextSteps[2].asset_id, "appointment-api");
assert.equal(connectionProblem("gateway", "appointment-api", links, nextSteps), "같은 자산 구간에 이미 공격 단계가 있습니다.");
assert.equal(connectionProblem("appointment-api", "gateway", links, steps), "환경에 등록되지 않은 연결입니다.");
assert.equal(connectionProblem("gateway", "gateway", links, steps), "서로 다른 출발·도착 자산을 선택하세요.");
