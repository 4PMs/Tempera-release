import assert from "node:assert/strict";
import { addressHint } from "./addressHints.ts";

assert.equal(addressHint("http://10.10.10.0:3000"), "network");
assert.equal(addressHint("10.10.10.0:3000"), "network", "without a scheme too");
assert.equal(addressHint("https://192.168.1.255/app"), "broadcast");
assert.equal(addressHint("http://10.10.10.100:3000"), null, "the target-vm itself");
assert.equal(addressHint("http://10.10.10.10"), null);
assert.equal(addressHint("http://target.lab:3000"), null, "a name is not judged");
assert.equal(addressHint("http://10.10.10.300"), null, "not an address at all");
assert.equal(addressHint(""), null);
assert.equal(addressHint("not a url"), null);
console.log("address hints ok");
