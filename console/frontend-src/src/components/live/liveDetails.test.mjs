import assert from "node:assert/strict";
import { counted, kindsIn, yesNo } from "./liveDetails.ts";

assert.equal(counted(null, "건", "측정되지 않음"), "측정되지 않음", "not recorded is not zero");
assert.equal(counted(0, "건", "측정되지 않음"), "0건");
assert.equal(counted(1234, "회", "—"), "1,234회");
assert.equal(yesNo(true, "됨", "안 됨", "알 수 없음"), "됨");
assert.equal(yesNo(false, "됨", "안 됨", "알 수 없음"), "안 됨");
assert.equal(yesNo(undefined, "됨", "안 됨", "알 수 없음"), "알 수 없음");
assert.deepEqual(kindsIn([{ kind: "policy_denied" }, { kind: "awaiting_approval" }, { kind: "nonsense" }]), ["awaiting_approval", "policy_denied"], "known kinds only, in reading order");
assert.deepEqual(kindsIn(undefined), []);
console.log("live details tests passed");
