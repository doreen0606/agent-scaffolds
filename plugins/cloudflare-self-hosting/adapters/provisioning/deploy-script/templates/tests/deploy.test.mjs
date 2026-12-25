import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { describe, test } from "node:test";
import { fileURLToPath } from "node:url";

const SCRIPTS = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "../scripts",
);
const deployModule = await import(path.join(SCRIPTS, "deploy.mjs"));
const { isWorkersBuild } = await import(path.join(SCRIPTS, "prepare-build.mjs"));
const { deploy, ensureQueueExists, planGeneratedSecrets, generateVapidKeys, extractOption, pickOptions } = deployModule;

const missingQueue = (name) => ({ exitCode: 1, stdout: "", stderr: `Queue "${name}" does not exist.` });
const ok = (stdout = "") => ({ exitCode: 0, stdout, stderr: "" });

function scriptedRunner(results) {
  const calls = [];
  const run = async (args, options) => {
    const snapshot = { args: [...args], options };
    const file = args[args.indexOf("--secrets-file") + 1];
    if (args.includes("--secrets-file")) snapshot.secrets = JSON.parse(await readFile(file, "utf8"));
    calls.push(snapshot);
    const next = results.shift();
    assert.ok(next, `unexpected wrangler call: ${args.join(" ")}`);
    return next;
  };
  return { calls, run };
}

describe("prepare-build", () => {
  test("only provisions inside Workers Builds", () => {
    assert.equal(isWorkersBuild({ WORKERS_CI: "1" }), true);
    assert.equal(isWorkersBuild({}), false);
  });
});

describe("ensureQueueExists", () => {
  test("keeps an existing queue", async () => {
    const { calls, run } = scriptedRunner([ok("Queue Name")]);
    assert.equal(await ensureQueueExists("q", ["--config", "w.toml"], run), "exists");
    assert.deepEqual(calls.map((c) => c.args), [["queues", "info", "q", "--config", "w.toml"]]);
  });

  test("creates a missing queue", async () => {
    const { calls, run } = scriptedRunner([missingQueue("q"), ok("Created")]);
    assert.equal(await ensureQueueExists("q", [], run), "created");
    assert.deepEqual(calls.map((c) => c.args[1]), ["info", "create"]);
  });

  test("accepts a queue created concurrently by another build", async () => {
    const { run } = scriptedRunner([missingQueue("q"), { exitCode: 1, stdout: "", stderr: "already exists" }, ok()]);
    assert.equal(await ensureQueueExists("q", [], run), "exists");
  });

  test("reports a creation failure with a permissions hint", async () => {
    const { run } = scriptedRunner([missingQueue("q"), { exitCode: 1, stdout: "", stderr: "permission denied" }, missingQueue("q")]);
    await assert.rejects(ensureQueueExists("q", [], run), /Queues Edit.*permission denied/s);
  });

  test("does not create when inspection fails for another reason", async () => {
    const { calls, run } = scriptedRunner([{ exitCode: 1, stdout: "", stderr: "Authentication error" }]);
    await assert.rejects(ensureQueueExists("q", [], run), /Unable to inspect/);
    assert.equal(calls.length, 1);
  });
});

describe("planGeneratedSecrets", () => {
  const groups = [{ names: ["A_PUB", "A_PRIV"], generate: () => ({}) }];
  test("generates on first deploy (worker missing) and when the group is absent", () => {
    assert.equal(planGeneratedSecrets(null, groups).length, 1);
    assert.equal(planGeneratedSecrets(new Set(["OTHER"]), groups).length, 1);
  });
  test("never rotates a complete group", () => {
    assert.deepEqual(planGeneratedSecrets(new Set(["A_PUB", "A_PRIV"]), groups), []);
  });
  test("refuses to repair half a key pair", () => {
    assert.throws(() => planGeneratedSecrets(new Set(["A_PUB"]), groups), /Refusing to rotate/);
  });
});

describe("deploy flow", () => {
  const queueOk = ok("Queue Name");
  const secretList = (names) => ok(JSON.stringify(names.map((name) => ({ name, type: "secret_text" }))));

  test("first deploy generates VAPID keys and passes them via a temp secrets file", async () => {
    const workerMissing = { exitCode: 1, stdout: "", stderr: "Worker x not found. If this is a new Worker, run `wrangler deploy`" };
    const { calls, run } = scriptedRunner([queueOk, workerMissing, ok()]);
    assert.equal(await deploy([], run), 0);
    const deployCall = calls.at(-1);
    assert.equal(deployCall.args[0], "deploy");
    assert.match(deployCall.secrets.VAPID_PUBLIC_KEY, /^[A-Za-z0-9_-]{87}$/);
    assert.match(deployCall.secrets.VAPID_PRIVATE_KEY, /^[A-Za-z0-9_-]{43}$/);
  });

  test("later deploys keep existing secrets and pass no secrets file", async () => {
    const { calls, run } = scriptedRunner([queueOk, secretList(["VAPID_PUBLIC_KEY", "VAPID_PRIVATE_KEY"]), ok()]);
    assert.equal(await deploy(["--env", "prod"], run), 0);
    assert.deepEqual(calls.at(-1).args, ["deploy", "--env", "prod"]);
    assert.deepEqual(calls[1].args, ["secret", "list", "--format", "json", "--env", "prod"]);
  });

  test("aborts before deploying when only one VAPID secret exists", async () => {
    const { calls, run } = scriptedRunner([queueOk, secretList(["VAPID_PUBLIC_KEY"])]);
    await assert.rejects(deploy([], run), /Refusing to rotate/);
    assert.equal(calls.some((c) => c.args[0] === "deploy"), false);
  });

  test("--dry-run skips provisioning entirely", async () => {
    const { calls, run } = scriptedRunner([ok()]);
    await deploy(["--dry-run"], run);
    assert.deepEqual(calls.map((c) => c.args), [["deploy", "--dry-run"]]);
  });
});

describe("helpers", () => {
  test("VAPID keys have the fixed widths web-push expects", () => {
    const keys = generateVapidKeys();
    assert.equal(Buffer.from(keys.VAPID_PUBLIC_KEY, "base64url").length, 65);
    assert.equal(Buffer.from(keys.VAPID_PRIVATE_KEY, "base64url").length, 32);
  });
  test("option parsing", () => {
    assert.deepEqual(pickOptions(["--env", "prod", "--minify", "--config=w.toml"], ["--env", "--config"]), ["--env", "prod", "--config=w.toml"]);
    assert.deepEqual(extractOption(["a", "--secrets-file", "s.json"], "--secrets-file"), { rest: ["a"], value: "s.json" });
    assert.throws(() => extractOption(["--secrets-file"], "--secrets-file"), /requires a value/);
    assert.throws(() => extractOption(["--x=1", "--x=2"], "--x"), /only be given once/);
  });
});
