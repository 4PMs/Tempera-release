import assert from "node:assert/strict";
import { test } from "node:test";
import { logicalEnvironmentOf } from "./logicalEnvironment.ts";

test("managed target runs belong to the catalog environment without losing explicit external targets", () => {
  const mapping = new Map([["JS-003", "juice_shop"]]);
  const names = new Set(["juice_shop", "modubank-rocky93-v1"]);
  assert.equal(logicalEnvironmentOf({ environment: "target-1", scenario: "JS-003" }, mapping, names), "juice_shop");
  assert.equal(logicalEnvironmentOf({ environment: "modubank-rocky93-v1", scenario: "JS-003" }, mapping, names), "modubank-rocky93-v1");
  assert.equal(logicalEnvironmentOf({ environment: "target-2", scenario: "unlisted" }, mapping, names), "target-2");
});
