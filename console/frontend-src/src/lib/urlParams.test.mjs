import assert from "node:assert/strict";
import { readUrlParam, withUrlParam } from "./urlParams.ts";

assert.equal(readUrlParam("?q=abc", "q", ""), "abc");
assert.equal(readUrlParam("", "q", "x"), "x");
assert.equal(readUrlParam("?tier=bogus", "tier", "all", ["all", "custom"]), "all");
assert.equal(readUrlParam("?tier=custom", "tier", "all", ["all", "custom"]), "custom");
assert.equal(withUrlParam("", "q", "abc", ""), "?q=abc");
assert.equal(withUrlParam("?q=abc", "q", "", ""), "");
assert.equal(withUrlParam("?create=scenario", "q", "a b", ""), "?create=scenario&q=a+b");
assert.equal(withUrlParam("?status=failed&q=x", "status", "all", "all"), "?q=x");
console.log("URL param tests passed");
