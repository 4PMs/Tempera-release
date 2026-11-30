import assert from "node:assert/strict";
import { buildExchanges, isSensitiveKey, linkStep, parseBody, parseHttp, sensitiveFields, toEpoch } from "./sessionModel.ts";

const req = parseHttp("POST /rest/user/login HTTP/1.1\r\nHost: shop\r\nContent-Type: application/json\r\n\r\n{\"email\":\"a@b.c\",\"password\":\"x\"}");
assert.equal(req.kind, "request");
assert.equal(req.method, "POST");
assert.equal(req.path, "/rest/user/login");
assert.deepEqual(req.headers[0], ["Host", "shop"]);
assert.equal(parseBody(req).type, "json");
assert.deepEqual(sensitiveFields(req), ["password"]);

const res = parseHttp("HTTP/1.1 401 Unauthorized\r\nContent-Type: text/plain\r\n\r\nInvalid email or password.");
assert.equal(res.kind, "response");
assert.equal(res.status, 401);
assert.equal(res.reason, "Unauthorized");
assert.equal(parseBody(res).type, "text");
assert.equal(parseHttp("USER anonymous"), undefined);
assert.equal(parseBody(parseHttp("POST /x HTTP/1.1\r\nContent-Type: application/x-www-form-urlencoded\r\n\r\na=1&token=2")).type, "form");
assert.equal(parseBody(parseHttp("GET /x HTTP/1.1\r\n\r\n{\"cut\":")).type, "text");
assert.ok(isSensitiveKey("Authorization") && isSensitiveKey("api_key") && !isSensitiveKey("email"));

const message = (index, fromClient, text, timestamp) => ({ fromClient, packet: { index, timestamp, payload_text: text } });
const exchanges = buildExchanges([
  message(1, true, "GET /a HTTP/1.1\r\n\r\n", 100),
  message(2, false, "HTTP/1.1 200 OK\r\n\r\nok", 100.2),
  message(3, true, "220 FTP ready", 101),
  message(4, false, "HTTP/1.1 500 Oops\r\n\r\n", 102),
]);
assert.equal(exchanges.length, 3);
assert.equal(exchanges[0].kind, "http");
assert.equal(exchanges[0].response.packet.index, 2);
assert.equal(exchanges[1].kind, "raw");
assert.equal(exchanges[2].request, undefined);

const steps = [
  { seq: 0, method: "GET", path: "/a", timestamp: "1970-01-01T00:01:40.100Z" },
  { seq: 1, method: "GET", path: "/a", timestamp: 500_000 },
  { seq: 2, method: "POST", path: "/a", timestamp: 100 },
];
assert.equal(linkStep(exchanges[0], steps).seq, 0);
assert.equal(linkStep(exchanges[1], steps), undefined);
assert.equal(toEpoch(1_700_000_000_000), 1_700_000_000);
assert.equal(toEpoch("nope"), undefined);

console.log("sessionModel ok");
