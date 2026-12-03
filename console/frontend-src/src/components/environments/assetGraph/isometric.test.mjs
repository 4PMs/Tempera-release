import assert from "node:assert/strict";
import { deviceOf, isometricModel } from "./isometric.ts";

const asset = (id, asset_type = "server") => ({ id, name: id, asset_type });
const link = (id, from_asset_id, to_asset_id) => ({ id, from_asset_id, to_asset_id, label: id });
const assets = [asset("gateway", "gateway"), asset("web", "web-app"), asset("db", "mysql")];
const links = [link("http", "gateway", "web"), link("sql", "web", "db"), link("stale", "db", "deleted")];
const model = isometricModel(assets, links);
assert.equal(model.items.length, 3);
assert.equal(model.views[0].connectors.length, 2, "deleted asset references must not reach FossFLOW");
const positions = new Map(model.views[0].items.map((item) => [item.id, item.tile]));
assert.ok(positions.get("gateway").x < positions.get("web").x);
assert.ok(positions.get("web").x < positions.get("db").x);
assert.deepEqual(isometricModel([...assets].reverse(), links), model, "API row order must not shuffle the layout");

const cycle = isometricModel([...assets, asset("isolated")], [...links, link("cycle", "db", "gateway")]);
assert.equal(new Set(cycle.views[0].items.map(({ tile }) => `${tile.x}:${tile.y}`)).size, 4);
assert.deepEqual(isometricModel([], []).views[0].items, []);
assert.equal(deviceOf("postgresql"), "database");
assert.equal(deviceOf("firewall"), "network");
assert.equal(deviceOf("api"), "web");
assert.equal(deviceOf("file-store"), "files");
assert.deepEqual(isometricModel([{ ...asset("positioned"), tile: { x: 2, y: 4 } }], []).views[0].items[0].tile, { x: 2, y: 4 });
assert.equal(isometricModel([{ ...asset("compact"), address: "/a/long/internal/file/path", label_detail: "내장 저장소" }], []).items[0].description, "내장 저장소");
const unsafe = isometricModel([{ ...asset("unsafe"), description: '<img src=x onerror="alert(1)">' }], []);
assert.ok(!unsafe.items[0].description.includes("<img"), "asset descriptions must remain text in FossFLOW's rich-text panel");
console.log("isometric asset model: passed");
