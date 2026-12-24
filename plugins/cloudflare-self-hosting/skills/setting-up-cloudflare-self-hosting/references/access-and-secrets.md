# Login and secrets: Cloudflare Access JWT, fail-closed gate, encryption at rest

## Contents

- Threat model
- Why the Worker verifies the Access JWT itself
- Wiring the gate
- Fail-closed rules
- Local development and demo exceptions
- Encrypting stored credentials
- Key lifecycle (loss, rotation, migration)
- Review checklist

## Threat model

A self-hosted copy is run by someone who may not be technical. They click Deploy, and the app
then holds their credentials (bank logins, API tokens). Assume:

- The `workers.dev` URL is public until they finish the Access steps, and may become public
  again if someone toggles it back.
- They may keep the form's default values.
- The database can leak (export, a mis-bound demo Worker, a dashboard screenshot).

Therefore: authenticate in the Worker, not only at the edge. Refuse to run with placeholder
config. Store only ciphertext.

## Why the Worker verifies the Access JWT itself

Cloudflare Access at the edge is the login UI. The Worker still checks the
`Cf-Access-Jwt-Assertion` header (or the `CF_Authorization` cookie) because:

- If the Access app is removed, or the URL is switched back to Public, edge protection is gone.
  The Worker check still rejects requests.
- Other hostnames (preview URLs, custom domains added later) may not sit behind the same Access app.
- Verifying `aud` proves the request passed through *this* application, not some other Access
  app on the same team.

`src/access-auth.ts`, written by the generator, checks:

- **Algorithm pinned to `RS256`.** Never trust the header's `alg`: that blocks `none` and HS/RS confusion.
- **The `kid` exists** in `https://<team>.cloudflareaccess.com/cdn-cgi/access/certs`.
- **The signature verifies** with WebCrypto.
- **`iss`** equals the normalized team domain.
- **`aud`** contains `POLICY_AUD`, or one of the space/comma separated `POLICY_AUDS`.
- **`exp`** is in the future and **`nbf`** (if present) is in the past.

The JWKS is cached for 1 hour; an unknown `kid` forces one refetch, which covers key rotation.
Errors return a generic "invalid" message, so an attacker learns nothing from the response.

## Wiring the gate

`src/access-gate.ts` returns a `Response` to send, or `null` to continue:

```ts
// Hono
api.use("*", async (c, next) => (await accessGate(c.req.raw, c.env)) ?? next());

// Plain fetch handler
const denied = await accessGate(request, env);
if (denied) return denied;
```

Apply it to **every** `/api/*` route, before any handler reads the database. Static assets can
stay outside the gate, because Access at the edge covers the HTML. Data must not leak through
assets, though: no inlined user data in HTML.

## Fail-closed rules

| Condition | Response |
| --- | --- |
| `TEAM_DOMAIN` or `POLICY_AUD` missing or a placeholder | 503 `NOT_CONFIGURED`, with a message naming the missing setting |
| No token | 401 |
| Any verification failure | 401, generic message |
| `CONFIG_ENCRYPTION_KEY` missing, shorter than 32 chars, or a placeholder | The encrypt/decrypt call throws. Surface it as a setup error; never fall back to plaintext |

Never add a code path that treats "not configured" as "allow".

## Local development and demo exceptions

Each exception needs **two independent conditions**, so a single env flag can never open a
deployed Worker:

- **Local dev:** `LOCAL_DEV_MODE=true` **and** the request hostname is
  `localhost`/`127.0.0.1`/`[::1]`. On `*.workers.dev` the flag does nothing.
- **Demo:** `DEMO_MODE=true` **and** the app's `isDemoData(env)` returns true (e.g. a marker row
  only the demo seed writes). Then only GET/HEAD/OPTIONS pass. If the check throws, the gate
  treats it as false.

Set `LOCAL_DEV_MODE` and `DEMO_MODE` only in `.dev.vars` or a demo Worker's dashboard. Never put
them in `wrangler.toml` `[vars]` or `.dev.vars.example`: the deploy form reads that file and would
offer them to every deployer.

## Encrypting stored credentials

Use the generated `src/crypto.ts`:

```ts
const sealed = await encryptJson({ username, password }, env.CONFIG_ENCRYPTION_KEY);
await env.DB.prepare("UPDATE connectors SET config = ? WHERE id = ?").bind(sealed, id).run();

const config = await decryptJson<{ username: string; password: string }>(row.config, env.CONFIG_ENCRYPTION_KEY);
```

- **AES-GCM, random 12-byte IV per message.** GCM authenticates, so tampering or a wrong key throws.
- **Versioned envelope** `{v:1, alg, iv, ciphertext}`. A future v2 can change the algorithm or KDF without ambiguity.
- **The key is SHA-256(`CONFIG_ENCRYPTION_KEY`).** That is sound because the key is 256 bits of randomness from `openssl rand -hex 32`. Do not let deployers choose passphrases; the description must tell them to generate the key.
- **Encrypt everything secret:** passwords, API tokens, session cookies, refresh tokens. Non-secret display fields (bank name, last 4 digits) may stay plaintext, so lists work without decrypting.
- **Never log decrypted values** or return them from the API. Return "configured: true" plus masked hints.

## Key lifecycle (loss, rotation, migration)

- The form stores the key as a Worker secret. Later deploys from Workers Builds reuse it, so
  deployers enter it once.
- **Losing it is not fatal, only inconvenient:** stored credentials become unreadable and must be re-entered.
  Say exactly this in the README, and recommend a password manager.
- **Changing it has the same effect.** Rotation is not supported by the v1 envelope.
  If rotation is needed, add `kid` to the envelope and keep old keys readable. Don't
  re-encrypt in place without a backup.
- Moving to a new Worker that reuses the same D1 requires **the same key**.

## Review checklist

- [ ] Every `/api/*` route is behind `accessGate`, and no handler reads the DB before it runs
- [ ] Placeholder `TEAM_DOMAIN`/`POLICY_AUD` → 503, and deployed hostname + `LOCAL_DEV_MODE` → still gated
- [ ] No secret in `[vars]`, source, tests' fixtures that ship, or logs
- [ ] All stored credentials go through `encryptJson`, and the API never returns them decrypted
- [ ] README states: Access steps, key generation, consequence of key loss
