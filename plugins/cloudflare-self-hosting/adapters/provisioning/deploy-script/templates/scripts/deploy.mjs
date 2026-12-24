// Idempotent deploy wrapper around `wrangler deploy`. Adapted from taiwan-fin-hub (MIT).
//
// 1. Ensures account resources the deploy button cannot create (Queues) exist; create-if-missing
//    and tolerant of a concurrent build creating them first.
// 2. Generates "generate-once" secrets (e.g. VAPID keys) on first deploy only, passing them via
//    a 0600 temp file that is always deleted. Existing secrets are never rotated; a partially
//    configured group aborts the deploy instead of silently replacing half a key pair.
//
// Usage: node scripts/deploy.mjs [wrangler deploy args...] [--secrets-file extra.json]
// Edit CONFIG below; everything else is generic.

import { createECDH } from "node:crypto";
import { spawn } from "node:child_process";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

export const CONFIG = {
  queues: ["{{scaffold.app_name}}-jobs"],
  generatedSecretGroups: [
    // Delete this group if the app does not send Web Push notifications.
    { names: ["VAPID_PUBLIC_KEY", "VAPID_PRIVATE_KEY"], generate: generateVapidKeys },
  ],
};

const scriptPath = fileURLToPath(import.meta.url);
const repositoryDirectory = resolve(dirname(scriptPath), "..");
const wranglerScript = join(repositoryDirectory, "node_modules", "wrangler", "bin", "wrangler.js");
// Wrangler flags that select which Worker/account context a sub-command talks to.
const CONTEXT_FLAGS = ["--cwd", "--config", "-c", "--env", "-e", "--env-file"];

export function runWrangler(args, { capture = false } = {}) {
  return new Promise((resolvePromise, rejectPromise) => {
    const child = spawn(process.execPath, [wranglerScript, ...args], {
      env: { ...process.env, XDG_CONFIG_HOME: process.env.XDG_CONFIG_HOME ?? ".wrangler-config" },
      stdio: capture ? ["ignore", "pipe", "pipe"] : "inherit",
    });
    let stdout = "";
    let stderr = "";
    child.stdout?.on("data", (chunk) => (stdout += chunk));
    child.stderr?.on("data", (chunk) => (stderr += chunk));
    child.once("error", rejectPromise);
    child.once("close", (exitCode) => resolvePromise({ exitCode, stdout, stderr }));
  });
}

export function pickOptions(args, names) {
  const picked = [];
  for (let i = 0; i < args.length; i += 1) {
    const name = names.find((n) => args[i] === n || args[i].startsWith(`${n}=`));
    if (!name) continue;
    picked.push(args[i]);
    if (args[i] === name && args[i + 1]) picked.push(args[(i += 1)]);
  }
  return picked;
}

export function extractOption(args, name) {
  const rest = [];
  const values = [];
  for (let i = 0; i < args.length; i += 1) {
    if (args[i] === name) {
      const value = args[i + 1];
      if (!value || value.startsWith("-")) throw new Error(`${name} requires a value.`);
      values.push(value);
      i += 1;
    } else if (args[i].startsWith(`${name}=`)) {
      values.push(args[i].slice(name.length + 1));
    } else {
      rest.push(args[i]);
    }
  }
  if (values.length > 1) throw new Error(`${name} can only be given once.`);
  return { rest, value: values[0] ?? null };
}

export async function ensureQueueExists(queue, contextArgs, run = runWrangler) {
  const inspect = () => run(["queues", "info", queue, ...contextArgs], { capture: true });
  const existing = await inspect();
  if (existing.exitCode === 0) return "exists";
  if (!`${existing.stdout}\n${existing.stderr}`.includes(`Queue "${queue}" does not exist`)) {
    throw new Error(`Unable to inspect Queue '${queue}'.\n${existing.stderr.trim()}`);
  }
  const created = await run(["queues", "create", queue, ...contextArgs], { capture: true });
  if (created.exitCode === 0) return "created";
  // A concurrent build may have created it between our check and our create.
  if ((await inspect()).exitCode === 0) return "exists";
  throw new Error(`Unable to create Queue '${queue}'. Does the build token have Queues Edit?\n${created.stderr.trim()}`);
}

export async function ensureQueues(contextArgs, run = runWrangler, queues = CONFIG.queues) {
  for (const queue of queues) {
    console.log(`[deploy] Queue '${queue}': ${await ensureQueueExists(queue, contextArgs, run)}`);
  }
}

/** Pure: decide which secret groups to generate given the names the Worker already has. */
export function planGeneratedSecrets(existingNames, groups = CONFIG.generatedSecretGroups) {
  const toGenerate = [];
  for (const group of groups) {
    const present = group.names.filter((name) => existingNames?.has(name));
    if (present.length === group.names.length) continue;
    if (present.length > 0) {
      throw new Error(
        `Worker has only ${present.join(", ")} of ${group.names.join(", ")}. Refusing to rotate; restore the missing secret(s) manually.`,
      );
    }
    toGenerate.push(group);
  }
  return toGenerate;
}

async function existingSecretNames(contextArgs, run = runWrangler) {
  const result = await run(["secret", "list", "--format", "json", ...contextArgs], { capture: true });
  const output = `${result.stdout}\n${result.stderr}`;
  if (result.exitCode !== 0 && /worker .* not found|new worker, run .*wrangler deploy/i.test(output)) {
    return null; // first deploy: the Worker does not exist yet
  }
  if (result.exitCode !== 0) throw new Error(`Unable to list Worker secrets.\n${result.stderr.trim()}`);
  const parsed = JSON.parse(result.stdout);
  if (!Array.isArray(parsed)) throw new Error("Unexpected `wrangler secret list` output.");
  return new Set(parsed.map((secret) => secret?.name).filter(Boolean));
}

export function generateVapidKeys() {
  const curve = createECDH("prime256v1");
  curve.generateKeys();
  // web-push expects fixed widths: 65-byte uncompressed public key, 32-byte private key.
  const pad = (buffer, size) => Buffer.concat([Buffer.alloc(Math.max(0, size - buffer.length)), buffer]);
  return {
    VAPID_PUBLIC_KEY: pad(curve.getPublicKey(), 65).toString("base64url"),
    VAPID_PRIVATE_KEY: pad(curve.getPrivateKey(), 32).toString("base64url"),
  };
}

async function readSuppliedSecrets(file) {
  if (!file) return {};
  const content = await readFile(resolve(file), "utf8");
  let parsed;
  try {
    parsed = JSON.parse(content);
  } catch {
    throw new Error(`--secrets-file ${file} must be a JSON object of string values.`);
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new Error(`--secrets-file ${file} must be a JSON object.`);
  }
  return parsed;
}

export async function deploy(args = process.argv.slice(2), run = runWrangler) {
  if (args.includes("--dry-run")) return (await run(["deploy", ...args])).exitCode ?? 1;

  const contextArgs = pickOptions(args, CONTEXT_FLAGS);
  await ensureQueues(contextArgs, run);

  const { rest, value: secretsFile } = extractOption(args, "--secrets-file");
  const supplied = await readSuppliedSecrets(secretsFile);
  const existing = await existingSecretNames(pickOptions(args, [...CONTEXT_FLAGS, "--name"]), run);
  const groups = planGeneratedSecrets(existing).filter(
    (group) => !group.names.every((name) => typeof supplied[name] === "string"),
  );

  if (groups.length === 0 && !secretsFile) return (await run(["deploy", ...rest])).exitCode ?? 1;

  const directory = await mkdtemp(join(tmpdir(), "deploy-secrets-"));
  try {
    const generated = Object.assign({}, ...groups.map((group) => group.generate()));
    for (const group of groups) console.log(`[deploy] Generating first-deploy secrets: ${group.names.join(", ")}`);
    const file = join(directory, "secrets.json");
    await writeFile(file, `${JSON.stringify({ ...supplied, ...generated })}\n`, { mode: 0o600 });
    return (await run(["deploy", ...rest, "--secrets-file", file])).exitCode ?? 1;
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
}

if (process.argv[1] && resolve(process.argv[1]) === scriptPath) {
  try {
    process.exitCode = await deploy();
  } catch (error) {
    console.error(`[deploy] ${error instanceof Error ? error.message : error}`);
    process.exitCode = 1;
  }
}
