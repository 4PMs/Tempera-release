import assert from "node:assert/strict";
import { assetAddress, matchingAssets } from "./targetAddress.ts";

const base = "https://10.0.0.21:8443";
assert.equal(assetAddress("http://shop.lab/app/", base), "http://shop.lab/app");
assert.equal(assetAddress("10.0.0.21", base), "https://10.0.0.21:8443", "the environment's own host gets its port");
assert.equal(assetAddress("10.0.0.21:9000", base), "https://10.0.0.21:9000", "a written port is kept");
assert.equal(assetAddress("10.0.0.22", base), "https://10.0.0.22", "another host does not borrow the port");
assert.equal(assetAddress("shop.lab/api", null), "http://shop.lab/api");
assert.equal(assetAddress("bad host", "not a url"), "http://bad host");

const assets = [{ id: "a", name: "api", asset_type: "server", address: "10.0.0.5:3000" }, { id: "b", name: "db", address: "" }, { id: "c", name: "web", asset_type: "web", address: "shop.lab" }];
assert.deepEqual(matchingAssets(assets, "").map((a) => a.id), ["a", "c"], "an asset without an address cannot be aimed at");
assert.deepEqual(matchingAssets(assets, "WEB").map((a) => a.id), ["c"]);
console.log("target address tests passed");
