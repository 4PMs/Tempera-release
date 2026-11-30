import assert from "node:assert/strict";
import { groupTools, matchingTools, setMany } from "./toolModel.ts";

const tools = [{ name: "python3", category: "scripting", description: "Python 3" }, { name: "curl", category: "http", description: "HTTP requests" }, { name: "bash", category: "shell" }, { name: "sh", category: "shell" }, { name: "mytool" }];
assert.deepEqual(matchingTools(tools, "").length, 5);
assert.deepEqual(matchingTools(tools, " HTTP ").map((t) => t.name), ["curl"], "name, category and description are searched");
assert.deepEqual(groupTools(tools).map((g) => [g.category, g.tools.length]), [["scripting", 1], ["http", 1], ["shell", 2], ["other", 1]]);
assert.deepEqual(setMany([], ["bash", "sh"], false), ["bash", "sh"]);
assert.deepEqual(setMany(["bash", "sh", "nmap"], ["bash", "sh"], true), ["nmap"]);
assert.deepEqual(setMany(["bash"], ["bash", "sh"], false), ["bash", "sh"], "no duplicates");
console.log("tool model tests passed");
