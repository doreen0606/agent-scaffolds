// Tests for the security-critical templates exactly as shipped (Node 23.6+ strips TS types).
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

const TEMPLATES = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "../src",
);
const { encryptJson, decryptJson, encryptionKeyProblem } = await import(path.join(TEMPLATES, "crypto.ts"));
const auth = await import(path.join(TEMPLATES, "access-auth.ts"));

// access-gate.ts imports "./access-auth" without an extension (bundler style). Node needs the
// extension, so load a temp copy with the specifier rewritten; the code under test is identical.
const gateDir = mkdtempSync(path.join(tmpdir(), "access-gate-"));
writeFileSync(path.join(gateDir, "access-auth.ts"), readFileSync(path.join(TEMPLATES, "access-auth.ts")));
writeFileSync(
  path.join(gateDir, "access-gate.ts"),
  readFileSync(path.join(TEMPLATES, "access-gate.ts"), "utf8").replace('from "./access-auth"', 'from "./access-auth.ts"'),
);
const { accessGate } = await import(pathToFileURL(path.join(gateDir, "access-gate.ts")).href);
process.on("exit", () => rmSync(gateDir, { recursive: true, force: true }));

const KEY = "a".repeat(16) + "0123456789abcdef0123456789abcdef0123456789abcdef";

describe("crypto template", () => {
  test("round-trips JSON and never stores plaintext", async () => {
    const secret = { username: "alice", password: "hunter2" };
    const sealed = await encryptJson(secret, KEY);
    assert.doesNotMatch(sealed, /hunter2|alice/);
    assert.deepEqual(await decryptJson(sealed, KEY), secret);
  });

  test("uses a fresh IV per message", async () => {
    const [a, b] = [await encryptJson("x", KEY), await encryptJson("x", KEY)];
    assert.notEqual(JSON.parse(a).iv, JSON.parse(b).iv);
  });

  test("fails to decrypt with a different key", async () => {
    const sealed = await encryptJson({ a: 1 }, KEY);
    await assert.rejects(decryptJson(sealed, "f".repeat(64)));
  });

  test("fails to decrypt tampered ciphertext", async () => {
    const envelope = JSON.parse(await encryptJson({ a: 1 }, KEY));
    const bytes = Buffer.from(envelope.ciphertext, "base64");
    bytes[0] ^= 1;
    envelope.ciphertext = bytes.toString("base64");
    await assert.rejects(decryptJson(JSON.stringify(envelope), KEY));
  });

  test("rejects missing, short and placeholder keys", async () => {
    assert.match(encryptionKeyProblem(undefined), /at least 32/);
    assert.match(encryptionKeyProblem("short"), /at least 32/);
    assert.match(encryptionKeyProblem("replace-with-output-of-openssl-rand-hex-32"), /placeholder/);
    assert.equal(encryptionKeyProblem(KEY), undefined);
    await assert.rejects(encryptJson({}, "replace-with-at-least-32-random-characters"), /placeholder/);
  });
});

const TEAM = "https://team.cloudflareaccess.com";
const AUD = "aud-tag-123";
const env = { TEAM_DOMAIN: TEAM, POLICY_AUD: AUD };

async function signingSetup() {
  const pair = await crypto.subtle.generateKey(
    { name: "RSASSA-PKCS1-v1_5", modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: "SHA-256" },
    true,
    ["sign", "verify"],
  );
  const jwk = { ...(await crypto.subtle.exportKey("jwk", pair.publicKey)), kid: "k1" };
  return { privateKey: pair.privateKey, jwks: { keys: [jwk] } };
}

const b64url = (value) => Buffer.from(typeof value === "string" ? value : JSON.stringify(value)).toString("base64url");

async function makeToken(privateKey, payload, header = { alg: "RS256", kid: "k1" }) {
  const signingInput = `${b64url(header)}.${b64url(payload)}`;
  const signature = await crypto.subtle.sign("RSASSA-PKCS1-v1_5", privateKey, new TextEncoder().encode(signingInput));
  return `${signingInput}.${Buffer.from(signature).toString("base64url")}`;
}

const now = () => Math.floor(Date.now() / 1000);
const validPayload = () => ({ iss: TEAM, aud: [AUD], exp: now() + 600, nbf: now() - 5, email: "me@example.com" });
const requestWith = (token, url = "https://app.example.workers.dev/api/x", method = "GET") =>
  new Request(url, { method, headers: token ? { "Cf-Access-Jwt-Assertion": token } : {} });

describe("access-auth template", () => {
  let keys;
  let fetchCalls;
  const realFetch = globalThis.fetch;

  beforeEach(async () => {
    keys ??= await signingSetup();
    fetchCalls = 0;
    auth.resetJwksCache();
    globalThis.fetch = async (url) => {
      fetchCalls += 1;
      assert.equal(String(url), `${TEAM}/cdn-cgi/access/certs`);
      return Response.json(keys.jwks);
    };
  });
  afterEach(() => {
    globalThis.fetch = realFetch;
  });

  test("accepts a valid token from the header or the CF_Authorization cookie", async () => {
    const token = await makeToken(keys.privateKey, validPayload());
    assert.deepEqual(await auth.verifyAccessRequest(requestWith(token), env), { ok: true, email: "me@example.com" });
    const cookieRequest = new Request("https://x.dev/api", { headers: { Cookie: `a=b; CF_Authorization=${token}` } });
    assert.equal((await auth.verifyAccessRequest(cookieRequest, env)).ok, true);
  });

  test("caches the JWKS between requests", async () => {
    const token = await makeToken(keys.privateKey, validPayload());
    await auth.verifyAccessRequest(requestWith(token), env);
    await auth.verifyAccessRequest(requestWith(token), env);
    assert.equal(fetchCalls, 1);
  });

  for (const [label, mutate] of [
    ["wrong audience", (p) => ({ ...p, aud: ["someone-else"] })],
    ["wrong issuer", (p) => ({ ...p, iss: "https://evil.cloudflareaccess.com" })],
    ["expired", (p) => ({ ...p, exp: now() - 1 })],
    ["missing exp", ({ exp, ...p }) => p],
    ["not yet valid", (p) => ({ ...p, nbf: now() + 600 })],
  ]) {
    test(`rejects a token with ${label}`, async () => {
      const token = await makeToken(keys.privateKey, mutate(validPayload()));
      assert.deepEqual(await auth.verifyAccessRequest(requestWith(token), env), {
        ok: false,
        status: 401,
        message: "Cloudflare Access JWT is invalid.",
      });
    });
  }

  test("rejects alg=none and a forged signature", async () => {
    const unsigned = `${b64url({ alg: "none", kid: "k1" })}.${b64url(validPayload())}.`;
    assert.equal((await auth.verifyAccessRequest(requestWith(unsigned), env)).ok, false);
    const other = await signingSetup();
    const forged = await makeToken(other.privateKey, validPayload());
    assert.equal((await auth.verifyAccessRequest(requestWith(forged), env)).ok, false);
  });

  test("refetches the JWKS once when the kid is unknown (key rotation)", async () => {
    const token = await makeToken(keys.privateKey, validPayload(), { alg: "RS256", kid: "rotated" });
    assert.equal((await auth.verifyAccessRequest(requestWith(token), env)).ok, false);
    assert.equal(fetchCalls, 2);
  });

  test("limits forced JWKS refetches for unknown kids to one per interval", async () => {
    const junk = await makeToken(keys.privateKey, validPayload(), { alg: "RS256", kid: "junk" });
    for (let i = 0; i < 5; i += 1) await auth.verifyAccessRequest(requestWith(junk), env);
    assert.equal(fetchCalls, 2); // initial fetch + one forced refresh
  });

  test("requires a token", async () => {
    assert.equal((await auth.verifyAccessRequest(requestWith(undefined), env)).status, 401);
  });

  test("fails closed with 503 while deploy-form placeholders are still set", async () => {
    const token = await makeToken(keys.privateKey, validPayload());
    const placeholderEnv = { TEAM_DOMAIN: "https://placeholder.invalid", POLICY_AUD: "temporary-placeholder" };
    const result = await auth.verifyAccessRequest(requestWith(token), placeholderEnv);
    assert.equal(result.status, 503);
    assert.match(result.message, /TEAM_DOMAIN/);
    const audOnly = await auth.verifyAccessRequest(requestWith(token), { TEAM_DOMAIN: TEAM, POLICY_AUD: "temporary-placeholder" });
    assert.match(audOnly.message, /POLICY_AUD/);
    assert.equal(fetchCalls, 0);
  });
});

describe("access-gate template", () => {
  const realFetch = globalThis.fetch;
  afterEach(() => {
    globalThis.fetch = realFetch;
  });

  test("LOCAL_DEV_MODE bypasses only for localhost", async () => {
    const devEnv = { LOCAL_DEV_MODE: "true" };
    assert.equal(await accessGate(requestWith(undefined, "http://localhost:8787/api/x"), devEnv), null);
    const deployed = await accessGate(requestWith(undefined, "https://app.example.workers.dev/api/x"), devEnv);
    assert.equal(deployed.status, 503);
  });

  test("DEMO_MODE allows reads and refuses writes only when the data is proven demo-only", async () => {
    const demoEnv = { DEMO_MODE: "1" };
    const proven = { isDemoData: async () => true };
    assert.equal(await accessGate(requestWith(undefined), demoEnv, proven), null);
    const write = await accessGate(requestWith(undefined, "https://x.dev/api/x", "POST"), demoEnv, proven);
    assert.equal(write.status, 403);
  });

  test("DEMO_MODE alone never opens the Worker", async () => {
    const demoEnv = { DEMO_MODE: "true", ...env };
    globalThis.fetch = async () => Response.json({ keys: [] });
    assert.equal((await accessGate(requestWith(undefined), demoEnv)).status, 401);
    assert.equal((await accessGate(requestWith(undefined), demoEnv, { isDemoData: async () => false })).status, 401);
    const throwing = { isDemoData: async () => { throw new Error("no settings table"); } };
    assert.equal((await accessGate(requestWith(undefined), demoEnv, throwing)).status, 401);
  });

  test("returns 401 JSON for a missing token on a configured Worker", async () => {
    globalThis.fetch = async () => {
      throw new Error("must not fetch JWKS without a token");
    };
    const denied = await accessGate(requestWith(undefined), env);
    assert.equal(denied.status, 401);
    assert.deepEqual(await denied.json(), {
      success: false,
      error: { code: "UNAUTHORIZED", message: "Cloudflare Access JWT is required." },
    });
  });
});
