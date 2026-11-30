import assert from "node:assert/strict";
import { createElement as h, Fragment } from "react";
import { selectOptions } from "./selectOptions.ts";

const parsed = selectOptions([
  h("option", { value: "" }, "New scenario"),
  h("optgroup", { label: "Catalog" },
    h("option", { value: "catalog:a" }, "Same title"),
    h("option", { value: "catalog:b" }, "Same title")),
  h(Fragment, null, h("option", { value: "draft:c", label: "Draft label" }, "c")),
  h("optgroup", { label: "Disabled", disabled: true }, h("option", { value: "d" }, "d")),
  h("option", { value: "e", disabled: true }, "e"),
]);
const options = parsed.filter((entry) => entry.kind === "option");
assert.deepEqual(options.map((option) => option.value), ["", "catalog:a", "catalog:b", "draft:c", "d", "e"]);
assert.equal(options.find((option) => option.value === "catalog:b").label, "Same title");
assert.equal(options[3].label, "Draft label");
assert.deepEqual(options.map((option) => option.disabled), [false, false, false, false, true, true]);
assert.deepEqual(parsed.filter((entry) => entry.kind === "group").map((entry) => entry.label), ["Catalog", "Disabled"]);
assert.deepEqual(selectOptions(null), []);
console.log("select options tests passed");
