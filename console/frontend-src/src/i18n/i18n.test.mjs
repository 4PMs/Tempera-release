import assert from "node:assert/strict";
import { readdir, readFile } from "node:fs/promises";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { translate } from "./translate.ts";

const dict = { 안녕: "Hello", "{n}개": "{n} items", 누락: "x {a}" };
assert.equal(translate("ko", dict, "안녕"), "안녕");
assert.equal(translate("en", dict, "안녕"), "Hello");
assert.equal(translate("en", dict, "없는 문구"), "없는 문구", "missing keys fall back to the Korean source");
assert.equal(translate("en", dict, "{n}개", { n: 3 }), "3 items");
assert.equal(translate("ko", dict, "{n}개", { n: 3 }), "3개");
assert.equal(translate("en", dict, "누락", {}), "x {a}", "unfilled placeholders stay visible");

// Every literal passed to t()/msg() must have an English entry with the same placeholders.
const root = fileURLToPath(new URL("..", import.meta.url));
async function files(dir) {
  const out = [];
  for (const entry of await readdir(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...(await files(path)));
    else if (/\.(ts|tsx)$/.test(entry.name) && !/i18n[\\/](en|index|translate)\.ts$/.test(path)) out.push(path);
  }
  return out;
}

const STRING = String.raw`"(?:[^"\\]|\\.)*"`;
const enSource = await readFile(new URL("./en.ts", import.meta.url), "utf8");
const en = new Map();
for (const match of enSource.matchAll(new RegExp(String.raw`^\s*(${STRING}):\s*(${STRING}),?\s*$`, "gm"))) {
  en.set(JSON.parse(match[1]), JSON.parse(match[2]));
}
assert.ok(en.size > 0, "en.ts must parse");

const placeholders = (text) => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort().join(",");
const problems = [];
const call = new RegExp(String.raw`(?<![\w.])(?:t|msg)\(\s*(?:(${STRING})|\x60)`, "g");
for (const file of await files(root)) {
  const source = await readFile(file, "utf8");
  for (const match of source.matchAll(call)) {
    if (!match[1]) {
      problems.push(`${file}: t()/msg() must use a plain string literal, not a template`);
      continue;
    }
    const key = JSON.parse(match[1]);
    if (!/[가-힣]/.test(key) && !en.has(key)) continue; // pure-ASCII labels such as "Run" need no entry
    if (!en.has(key)) problems.push(`${file}: missing English for ${JSON.stringify(key)}`);
    else if (placeholders(key) !== placeholders(en.get(key))) problems.push(`${file}: placeholder mismatch for ${JSON.stringify(key)}`);
  }
}
assert.deepEqual(problems, [], problems.join("\n"));
// Check canonical names too: navigation labels can reach msg() through variables.
const glossaryPath = new URL("../../../../docs/frontend/glossary.md", import.meta.url);
let glossary = "";
try {
  glossary = await readFile(glossaryPath, "utf8");
} catch (error) {
  if (error?.code !== "ENOENT") throw error;
  console.warn(`i18n glossary check skipped: ${glossaryPath.pathname}`);
}
for (const match of glossary.matchAll(/^\| ([^|]+) \| ([^|]+) \| [^|]*\|$/gm)) {
  const [, korean, english] = match.map((part) => part.trim());
  if (korean === "한글" || !/^[A-Za-z]/.test(english) || korean.includes(" / ")) continue;
  assert.equal(en.get(korean), english, `Glossary translation: ${korean}`);
}
console.log(`i18n tests passed (${en.size} entries)`);
