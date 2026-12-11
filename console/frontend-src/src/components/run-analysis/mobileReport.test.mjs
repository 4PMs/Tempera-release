import assert from "node:assert/strict";
import { recheckRequest, shortDigest } from "./mobileReport.ts";

const report = {
  app: { package_name: "owasp.mstg.uncrackable1", device_ref: "android-0123456789abcdef" },
  review_candidates: [
    { id: "mobile-allow-backup-review", recheck_available: true },
    { id: "mobile-client-side-secret-guard-review", recheck_available: false },
  ],
};

assert.deepEqual(recheckRequest(report, "mobile-allow-backup-review"), {
  mobile: { device_ref: "android-0123456789abcdef", package_name: "owasp.mstg.uncrackable1", verification_candidate_id: "mobile-allow-backup-review" },
});
assert.throws(() => recheckRequest(report, "mobile-client-side-secret-guard-review"), /다시 확인/);
assert.throws(() => recheckRequest(report, "unknown"), /다시 확인/);
assert.throws(() => recheckRequest({ ...report, app: { ...report.app, device_ref: null } }, "mobile-allow-backup-review"), /다시 확인/);
assert.equal(shortDigest("1da8bf57d266109f9a07c01bf7111a1975ce01f1"), "1da8bf57d266…");
assert.equal(shortDigest(null), "—");
