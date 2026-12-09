import assert from "node:assert/strict";
import { suggestName } from "./registerModel.ts";

assert.equal(suggestName("10.20.30.40"), "10.20.30.40");
assert.equal(suggestName("https://www.acme.com/v1/users"), "acme.com", "scheme, www and path are left out");
assert.equal(suggestName("10.20.30.40:5432"), "10.20.30.40-5432", "a port keeps two services on one host apart");
assert.equal(suggestName("https://shop.acme.com:443"), "shop.acme.com", "the default port is not a port");
assert.equal(suggestName("  "), "");
assert.equal(suggestName("not an address"), "");
console.log("register model tests passed");
