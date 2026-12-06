// Generate src/contracts.ts from ../../schemas/contracts.bundle.json (exported from libs/contracts).
//   npm run gen:types        write
//   npm run check:types      CI: fail if src/contracts.ts is out of date
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { compile } from "json-schema-to-typescript";

const bundlePath = new URL("../../../schemas/contracts.bundle.json", import.meta.url);
const outPath = new URL("../src/contracts.ts", import.meta.url);

const bundle = JSON.parse(readFileSync(bundlePath, "utf8"));

// Pydantic gives every field a "title" ("Verdict", "Score"...). json-schema-to-typescript turns each
// into a named alias, and a field named like a model then steals the model's name (Verdict -> Verdict1).
// Keep titles only on the $defs themselves.
function stripTitles(node, isDef) {
  if (Array.isArray(node)) return node.forEach((n) => stripTitles(n, false));
  if (node && typeof node === "object") {
    if (!isDef && typeof node.title === "string") delete node.title;
    for (const [k, v] of Object.entries(node)) {
      if (k === "$defs") for (const d of Object.values(v)) stripTitles(d, true);
      else stripTitles(v, false);
    }
  }
}
stripTitles(bundle, true);
const root = { title: "IdeaValidatorContracts", type: "object", additionalProperties: false, $defs: bundle.$defs };

const ts = await compile(root, "IdeaValidatorContracts", {
  bannerComment:
    "/* Generated from schemas/contracts.bundle.json by scripts/gen-types.mjs. Do not edit by hand. */",
  unreachableDefinitions: true,
  additionalProperties: false,
  style: { singleQuote: false, semi: true },
});

if (process.argv.includes("--check")) {
  const current = existsSync(outPath) ? readFileSync(outPath, "utf8") : "";
  if (current !== ts) {
    console.error("src/contracts.ts is out of date: run `npm run gen:types`");
    process.exit(1);
  }
  console.log("src/contracts.ts is up to date");
} else {
  writeFileSync(outPath, ts);
  console.log("wrote src/contracts.ts");
}
