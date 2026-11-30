import assert from "node:assert/strict";
import { adhocProblems, adhocSpec, adhocTargets, assetText, entriesOf, parseAsset } from "./adhocModel.ts";

assert.deepEqual(entriesOf("a.com\n b.com ,a.com\n\n"), ["a.com", "b.com"], "lines or commas, trimmed, no repeats");

assert.deepEqual(parseAsset("Shop.Local"), { scheme: "http", host: "shop.local", port: null, path: "" });
assert.deepEqual(parseAsset("HTTPS://10.0.0.5:8443/api/"), { scheme: "https", host: "10.0.0.5", port: 8443, path: "/api" });
for (const bad of ["", "two words", "ftp://x.com", "http://", "-bad-.com", "host:notaport"]) assert.equal(parseAsset(bad), null, bad);
assert.equal(assetText(parseAsset("10.0.0.5:3000/admin/")), "http://10.0.0.5:3000/admin");

const home = "http://10.0.0.5:3000";
const ok = { goal: "find auth bypass", assets: "10.0.0.5:3000\n10.0.0.5:3000/admin", forbidden: "10.0.0.5:3000/admin/delete" };
assert.deepEqual(adhocProblems(ok, home), []);
const ids = (draft, env = home) => adhocProblems(draft, env).map((p) => p.id);
assert.deepEqual(ids({ goal: "", assets: "", forbidden: "" }), ["no-goal", "no-assets"]);
// with no address to aim at, the page's own address check speaks; the assets are not judged against nothing
assert.deepEqual(ids(ok, ""), []);
assert.deepEqual(ids({ ...ok, goal: "x".repeat(2001) }), ["goal-too-long"]);
assert.deepEqual(ids({ ...ok, assets: "bad address\nevil.test" }), ["bad:bad address", "outside:evil.test"], "each problem names its entry");
assert.deepEqual(ids({ ...ok, forbidden: "other.host" }), ["forbidden-outside:other.host"]);
assert.deepEqual(ids({ ...ok, assets: Array.from({ length: 33 }, () => "10.0.0.5:3000/p").map((x, i) => x + i).join("\n") }), ["too-many"]);
assert.deepEqual(ids({ ...ok, assets: "evil.test\nevil.test, evil.test" }), ["outside:evil.test"], "the same problem is said once");

assert.deepEqual(adhocSpec({ goal: "  g  ", assets: "a\nb", forbidden: "" }), { goal: "g", assets: ["a", "b"], forbidden: [] });
assert.deepEqual(adhocTargets(ok).map((t) => [t.state, t.valid]), [["included", true], ["included", true], ["forbidden", true]]);
assert.equal(adhocTargets({ goal: "", assets: "x y", forbidden: "" })[0].valid, false);
console.log("adhoc model ok");
