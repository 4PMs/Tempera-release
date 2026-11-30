import { build } from "esbuild";
import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const source = await readFile(require.resolve("fossflow"), "utf8");
const namespace = source.match(/([\w$]+)=require\("@mui\/icons-material"\)/)?.[1];
if (!namespace) throw new Error("FossFLOW icon imports changed; update its renderer build.");
const icons = [...new Set([...source.matchAll(new RegExp(`\\b${namespace}\\.([\\w$]+)`, "g"))].map((match) => match[1]))];

// The published FossFLOW bundle contains React 18's JSX runtime. Bundle its own
// React root so the console can keep using React 19.
await build({
  entryPoints: [fileURLToPath(new URL("./fossflow-renderer.mjs", import.meta.url))],
  outfile: fileURLToPath(new URL("../public/fossflow-renderer.js", import.meta.url)),
  bundle: true,
  format: "esm",
  platform: "browser",
  target: "es2022",
  alias: { react: "react18", "react-dom": "react-dom18" },
  // FossFLOW's CommonJS namespace otherwise bundles MUI's entire icon catalog.
  plugins: [{ name: "fossflow-icons", setup(builder) {
    builder.onResolve({ filter: /^@mui\/icons-material$/ }, () => ({ path: "icons", namespace: "fossflow-icons" }));
    builder.onLoad({ filter: /.*/, namespace: "fossflow-icons" }, () => ({
      contents: icons.map((name) => `export { default as ${name} } from "@mui/icons-material/${name}.js";`).join("\n"),
      resolveDir: fileURLToPath(new URL("../", import.meta.url)),
    }));
  } }],
  define: { "process.env.NODE_ENV": '"production"' },
  minify: true,
  legalComments: "inline",
});
