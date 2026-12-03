import assert from "node:assert/strict";
import { assetNodeId, buildTopologyModel } from "./topology.ts";

const assets = [
  { id: "patient", name: "외부 환자", asset_type: "external" },
  { id: "portal", name: "환자 예약 포털", asset_type: "web" },
  { id: "gateway", name: "API 게이트웨이", asset_type: "api" },
];
const links = [
  { id: "entry", from_asset_id: "patient", to_asset_id: "portal", label: "웹 접속" },
  { id: "request", from_asset_id: "portal", to_asset_id: "gateway", label: "API 요청" },
];
const base = buildTopologyModel(assets, links);
const route = buildTopologyModel(assets, links, [{ id: "step-1", from_asset_id: "patient", to_asset_id: "portal", name: "포털 접근" }]);

assert.deepEqual(base.nodes.map((node) => node.id), route.nodes.map((node) => node.id));
assert.equal(base.nodes[0].id, assetNodeId("patient"));
assert.deepEqual(base.edges.map((edge) => [edge.source, edge.target]), route.edges.slice(0, links.length).map((edge) => [edge.source, edge.target]));
assert.deepEqual(route.edges.at(-1), {
  id: "route:step-1", source: assetNodeId("patient"), target: assetNodeId("portal"),
  relation: "exposes", props: { label: "포털 접근", route: true },
});
