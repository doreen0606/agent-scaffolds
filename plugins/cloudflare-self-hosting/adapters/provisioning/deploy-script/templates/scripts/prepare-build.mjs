// `prebuild` hook: inside Cloudflare Workers Builds (WORKERS_CI=1), create account resources
// the Deploy to Cloudflare button does not provision (Queues) before `wrangler deploy` runs.
// Locally it does nothing, so `npm run build` never touches your Cloudflare account.
//
// package.json: "prebuild": "node scripts/prepare-build.mjs"

import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { ensureQueues } from "./deploy.mjs";

const scriptPath = fileURLToPath(import.meta.url);

export function isWorkersBuild(environment = process.env) {
  return environment.WORKERS_CI === "1";
}

if (process.argv[1] && resolve(process.argv[1]) === scriptPath && isWorkersBuild()) {
  console.log("[build] Preparing Cloudflare resources.");
  try {
    await ensureQueues(["--config", resolve(dirname(scriptPath), "..", "wrangler.toml")]);
  } catch (error) {
    console.error(`[build] ${error instanceof Error ? error.message : error}`);
    process.exitCode = 1;
  }
}
