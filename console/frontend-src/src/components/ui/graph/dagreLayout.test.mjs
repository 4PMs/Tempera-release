import assert from "node:assert/strict";
import { layoutDag } from "./dagreLayout.ts";

const size = { w: 100, h: 40 };
const n = (id) => ({ id, ...size });

// a chain runs left to right, in order, and never overlaps
const chain = layoutDag([n("a"), n("b"), n("c")], [{ source: "a", target: "b" }, { source: "b", target: "c" }]);
const x = (id) => chain.nodes.get(id).x;
assert.ok(x("a") < x("b") && x("b") < x("c"), "ranks follow the edges");
assert.ok(x("b") >= x("a") + 100 + 60, "a rank gap separates neighbours");
assert.equal(chain.bounds.w, x("c") + 100 - x("a"));

// a path that returns to an earlier node (a cycle) still lays out, every node placed with finite coordinates
const loop = layoutDag([n("a"), n("b"), n("c")], [{ source: "a", target: "b" }, { source: "b", target: "c" }, { source: "c", target: "b" }, { source: "b", target: "b" }]);
assert.equal(loop.nodes.size, 3);
for (const box of loop.nodes.values()) assert.ok(Number.isFinite(box.x) && Number.isFinite(box.y));

// edges naming an unknown node are ignored instead of throwing; an empty graph has a unit frame
layoutDag([n("a")], [{ source: "a", target: "ghost" }]);
assert.deepEqual(layoutDag([], []).bounds, { x: 0, y: 0, w: 1, h: 1 });

// top-down puts ranks on y
const down = layoutDag([n("a"), n("b")], [{ source: "a", target: "b" }], { direction: "TB" });
assert.ok(down.nodes.get("a").y < down.nodes.get("b").y);
console.log("ok dagreLayout");
