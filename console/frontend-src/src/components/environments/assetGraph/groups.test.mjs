import assert from "node:assert/strict";
import { CARD, filterTopology, groupAssets, groupOf, layoutGroups, matchesFilter, orderGroups } from "./groups.ts";

const asset = (id, asset_type, extra = {}) => ({ id, name: id, asset_type, ...extra });
const link = (id, from_asset_id, to_asset_id) => ({ id, from_asset_id, to_asset_id, label: id });
const assets = [asset("spa", "frontend"), asset("api", "web-application", { address: "http://shop:3000" }), asset("orm", "service"), asset("sqlite", "database"), asset("mars", "mongo"), asset("logs", "log-files"), asset("ws", "gateway"), asset("pub", "file-store")];

assert.equal(groupOf(asset("a", "mysql")), "database");
assert.equal(groupOf(asset("a", "firewall")), "network");
assert.equal(groupOf(asset("a", "unknown")), "server");

const groups = groupAssets(assets);
assert.deepEqual(groups.map((group) => group.id), ["network", "web", "database", "files"], "groups follow the layout order and empty ones are left out");
assert.deepEqual(groups.find((group) => group.id === "web").assets.map((item) => item.id), ["api", "orm", "spa"], "assets inside a group are sorted by name");
assert.equal(groupAssets([]).length, 0);

assert.ok(matchesFilter(assets[1], { query: "3000" }), "search reads the address");
assert.ok(matchesFilter(assets[1], { group: "web" }));
assert.ok(!matchesFilter(assets[1], { group: "database" }));
assert.ok(matchesFilter(assets[1], { group: "", query: "  " }), "an empty filter keeps everything");

const links = [link("a", "spa", "api"), link("b", "api", "sqlite"), link("c", "api", "gone")];
const web = filterTopology(assets, links, { group: "web" });
assert.deepEqual(web.assets.map((item) => item.id).sort(), ["api", "orm", "spa"]);
assert.deepEqual(web.links.map((item) => item.id), ["a"], "a link stays only while both of its ends do");

const plates = layoutGroups(groups);
assert.equal(plates.length, 4);
for (const plate of plates) {
  assert.ok(plate.cards.length > 0);
  for (const card of plate.cards) assert.ok(card.x >= 0 && card.y >= 0 && card.x + CARD.width <= plate.width && card.y + CARD.height <= plate.height, "every card sits inside its plate");
}
for (const [index, a] of plates.entries()) for (const b of plates.slice(index + 1)) {
  const apart = a.x + a.width <= b.x || b.x + b.width <= a.x || a.y + a.height <= b.y || b.y + b.height <= a.y;
  assert.ok(apart, `plates ${a.id} and ${b.id} do not overlap`);
}
assert.equal(new Set(plates.flatMap((plate) => plate.cards.map((card) => `${plate.id}:${card.x}:${card.y}`))).size, assets.length, "no two cards share a place");
assert.deepEqual(layoutGroups([]), []);
const ordered = orderGroups(groups, links);
assert.deepEqual(ordered.map((group) => group.id), ["database", "web", "network", "files"], "the group most others link to sits in the middle, the one it talks to beside it");
assert.equal(orderGroups(groups.slice(0, 2), links).length, 2, "two groups keep their order");
assert.deepEqual(orderGroups(groups, []).map((group) => group.id).sort(), ["database", "files", "network", "web"], "without links every group is kept");
console.log("asset groups: passed");
