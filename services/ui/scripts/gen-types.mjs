// Generate src/contracts.ts from ../../schemas/contracts.bundle.json (exported from libs/contracts).
//   npm run gen:types        write
//   npm run check:types      CI: fail if src/contracts.ts is out of date
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { compile } from "json-schema-to-typescript";

const bundlePath = new URL("../../../schemas/contracts.bundle.json", import.meta.url);
const outPath = new URL("../src/contracts.ts", import.meta.url);

const bundle = JSON.parse(readFileSync(bundlePath, "utf8"));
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
