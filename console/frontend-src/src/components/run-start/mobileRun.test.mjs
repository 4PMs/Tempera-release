import assert from "node:assert/strict";
import { buildMobileRunRequest } from "./mobileRun.ts";

const request = buildMobileRunRequest(
  "android-0123456789abcdef",
  "owasp.mstg.uncrackable1",
  "backup_config",
  "mobile-lab",
);

assert.deepEqual(request, {
  environment: "mobile-lab",
  mobile: {
    device_ref: "android-0123456789abcdef",
    package_name: "owasp.mstg.uncrackable1",
  },
  initial_instruction: "백업 설정만 확인해줘",
});
assert.throws(
  () => buildMobileRunRequest("private-adb-serial", "owasp.mstg.uncrackable1", "profile"),
  /기기 참조/,
);
assert.throws(
  () => buildMobileRunRequest("android-0123456789abcdef", "not a package", "profile"),
  /패키지 이름/,
);
