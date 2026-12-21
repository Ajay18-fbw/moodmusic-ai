// Fails the build if the JavaScript loaded on first visit exceeds the budget
// (TECH_STACK.md section 2: 250 KB gzipped). Run after `pnpm build`.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { gzipSync } from "node:zlib";

const BUDGET_BYTES = 250 * 1024;
const dist = fileURLToPath(new URL("../dist/", import.meta.url));
const html = readFileSync(join(dist, "index.html"), "utf8");

const initialScripts = [
  ...html.matchAll(/<script[^>]+src="\/([^"]+\.js)"/g),
  ...html.matchAll(/<link[^>]+rel="modulepreload"[^>]+href="\/([^"]+\.js)"/g),
].map((match) => match[1]);

if (initialScripts.length === 0) {
  console.error("No initial scripts found in dist/index.html. Did the build run?");
  process.exit(1);
}

let total = 0;
for (const file of new Set(initialScripts)) {
  const size = gzipSync(readFileSync(join(dist, file))).length;
  total += size;
  console.log(`${(size / 1024).toFixed(1).padStart(8)} KB gz  ${file}`);
}
console.log(`${(total / 1024).toFixed(1).padStart(8)} KB gz  total (budget ${BUDGET_BYTES / 1024} KB)`);

if (total > BUDGET_BYTES) {
  console.error("Initial JavaScript is over budget.");
  process.exit(1);
}
