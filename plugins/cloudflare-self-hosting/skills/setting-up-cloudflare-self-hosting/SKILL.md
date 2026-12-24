---
name: setting-up-cloudflare-self-hosting
description: Makes a Cloudflare Workers repo safe for strangers to self-host through a Deploy to Cloudflare button. Generates Cloudflare Access JWT verification that fails closed, AES-GCM encryption for stored credentials, first-deploy provisioning and an upstream update path, chosen to fit the app, then makes the wrangler config account-neutral and adds deploy-form secret descriptions. Use when adding a one-click deploy button, turning a personal Worker or D1 app into a self-hostable template, protecting a self-hosted Worker with Cloudflare Access, encrypting user credentials in D1, or when deployed copies cannot pull updates. Not for Cloudflare Pages static sites, CI/CD that deploys your own production Worker, Zero Trust network setup, or Deploy buttons on other platforms.
---

# Setting up cloudflare-self-hosting

A deployer who clicks Deploy gets a copy of the repo in *their* Git account and *their*
Cloudflare account. The URL is public until they finish login setup, they may keep default
values, and the app will hold their credentials. So the repo must not depend on the author's
account, must **fail closed** until it is configured, and must store only ciphertext.

The security code is **low freedom**: `scripts/scaffold.py` writes the tested files
(`src/access-auth.ts`, `src/access-gate.ts`, `src/crypto.ts`, their tests, and the scripts for the
chosen adapters). Never re-implement JWT verification or encryption, and never edit the
generated files; the skill only wires them into the app.

Run scripts from the target repository root with the path of this skill's folder:
`python3 <this skill's folder>/scripts/<script>`. Run each script as its own command with the
literal path, not chained with `&&` or `;` and not through a shell variable: permission rules
match only the plain command.

## Workflow

```
- [ ] 1. Audit:      audit_deploy_readiness.py <repo>   (record FAILs)
- [ ] 2. Choose:     scaffold.py options; decide every port, or ask and wait
- [ ] 3. Generate:   scaffold.py apply --use ... --set app_name=... [--set upstream_repo=...]
- [ ] 4. Config:     account-neutral wrangler config, secrets out of [vars], .gitignore
- [ ] 5. Form:       package.json cloudflare.bindings descriptions and placeholders
- [ ] 6. Wire:       accessGate before every /api route; encryptJson around stored credentials
- [ ] 7. README:     Deploy button and Restrict, Connect, Verify, Updates steps
- [ ] 8. Verify:     audit 0 FAIL, node --test tests/, typecheck and build, scaffold.py check
```

**1. Audit.** Run `audit_deploy_readiness.py <repo>`. Every FAIL must be fixed before the button
is published. Read each WARN and either fix it or say why it is fine.

**2. Choose.** Run `scaffold.py options`. For each port it prints what the port is `decided by`,
the question to ask otherwise, and an `answer` per adapter.

- A port is decided only by its `decided by` line or by an existing lock file. A default is not a
  decision. "Make this self-hostable" does not say how copies get updates, so ask.
- Ask about all undecided ports in one message, in the user's language: the question, then every
  `answer` with its status and what it needs. Put the default first, marked as recommended, with
  the reason. Say what the repository already decided for the other port. Use the runtime's
  question tool when it has one; otherwise ask in the reply.
- Then stop and wait. Change no file, in this step or steps 3 to 7, until the user answers. When
  the user says to choose for them, take the recommended answers.
- Ask only about ports, not about values a default covers.

Once every port is decided, show the choice, one line per port:

```text
updates ────── <how copies get later versions> ───▶ <adapter> (<status>): <why>
provisioning ─ <Queues or generated keys, now or later> ─▶ <adapter> (<status>): <why>
```

| The app | updates |
| --- | --- |
| Is deployed to GitHub copies, the Deploy button's default | `github-actions` |
| Is deployed to GitLab copies, or deployers pull by hand | `manual` |
| Is a starting point that deployers own and change | `none` |

| The app | provisioning |
| --- | --- |
| Binds a Queue now or in a planned version, or generates keys on first deploy | `deploy-script` |
| Uses only D1, KV or R2, now and in planned versions | `none` |

Say plainly when a chosen adapter is `documented`: it is unit-tested but has not run against a
real Cloudflare account or GitHub repository.

**3. Generate.** Run `scaffold.py apply --target . --use updates=<id> --use provisioning=<id>
--set app_name=<worker name> [--set upstream_repo=OWNER/NAME]`. Take the app name from
`wrangler.toml` and the upstream repository from the request, `git remote get-url origin` or the
`repository` field in `package.json`. When none names it, keep the default `OWNER/REPO`: the
sync script refuses to run until it is set, and the audit warns. Say so, and do not stop to ask
about anything a default covers. If the plan lists conflicts, show them and ask; use `--force`
only with the user's approval.

**4. Config.** Start from [assets/wrangler.toml](assets/wrangler.toml).
- **Remove** `account_id`, `database_id`, KV ids and `routes`. Keep the author's real values in a gitignored `wrangler.private.toml`.
- **Move every secret out of `[vars]`.** The deploy form collects secrets.
- **Set `preview_urls = false`.**
- **Append [assets/gitignore.snippet](assets/gitignore.snippet)** to `.gitignore`.

**5. Form.** Merge [assets/package.cloudflare.json](assets/package.cloudflare.json) into
`package.json`. Every value the deployer must type gets a description: what it protects, that the
default must be changed, how to generate it (`openssl rand -hex 32`), and what breaks if it
changes later. Values known only after the first deploy keep the placeholders
`https://placeholder.invalid` and `temporary-placeholder`; the code treats those as unset. With
`provisioning=deploy-script`, add `"prebuild": "node scripts/prepare-build.mjs"` and edit
`CONFIG` in `scripts/deploy.mjs` only if the app needs more than the generated Queue.

**6. Wire.** Run `accessGate` before every `/api/*` handler, and before any database read. Hono:
`api.use("*", async (c, next) => (await accessGate(c.req.raw, c.env)) ?? next())`.
Add `TEAM_DOMAIN`, `POLICY_AUD`, `LOCAL_DEV_MODE` and `DEMO_MODE` to the `Env` type. Wrap every
stored password, token or cookie in `encryptJson(value, env.CONFIG_ENCRYPTION_KEY)` and decrypt
only where it is used. The API returns "configured" plus masked hints, never the decrypted value.

**7. README.** Insert [assets/README-deploy-section.md](assets/README-deploy-section.md), keeping
its order (Deploy, Restrict, Connect, Verify, Updates, Security model). With `updates=github-actions`,
the Updates step tells deployers to copy `deploy/github/sync-upstream.yml` into `.github/workflows/`.

**8. Verify.** Re-run the audit until it shows **0 FAIL**. Run `node --test tests/` (Node 23.6+
runs the `.ts` files directly), the project's typecheck and build, and `scaffold.py check --target .`.
Do not report completion while any of these fail. Finish by listing the steps the deployer does
by hand (enable Access, copy the AUD and team domain).

## Decisions that are easy to get wrong

| Situation | Do | Not |
| --- | --- | --- |
| The deploy form will not accept an empty field | Pre-fill an obviously fake placeholder that the code treats as unset | Leave a usable default such as `changeme` |
| Access is configured at the edge | Still verify the JWT in the Worker: signature, iss, aud, exp | Trust that the request "must have passed Access" |
| Local development | Bypass only when `LOCAL_DEV_MODE` **and** the host is localhost | A flag alone, or a bypass for `*.workers.dev` |
| A key is needed on first deploy | Generate once, pass it via a 0600 temp `--secrets-file`, never rotate | Regenerate on every deploy, or put it on argv |
| Only half a key pair exists | Abort and explain | Regenerate the missing half |
| A deployed copy needs updates | Three-way merge, single-parent commit, stop on conflict | `--allow-unrelated-histories`, force-push, importing upstream workflows |
| The encryption key is lost | Explain that credentials must be re-entered | Add a plaintext fallback |

## Gotchas

- Deploy to Cloudflare **does not copy `.github/workflows`**, and provisions resources **only at
  first deploy**. An update that adds a Queue needs `provisioning=deploy-script`.
- The form reads secrets from `.dev.vars.example`. Keep dev-only flags (`LOCAL_DEV_MODE`,
  `DEMO_MODE`) out of it.
- The Workers Builds token needs account-level **Queues Read + Edit** for `deploy-script`. Mention it in the docs.
- `access-gate.ts` imports `./access-auth` without an extension, which bundlers resolve.
  Node's test runner needs the extension; `tests/security.test.mjs` shows the rewrite.
- Placeholders → 503 `NOT_CONFIGURED`. That is correct behavior right after deploy; don't "fix" it into an allow.

## Reference

- Deploy button behavior, form, provisioning, demo mode, troubleshooting: [references/deploy-button.md](references/deploy-button.md)
- Threat model, JWT checks, fail-closed table, encryption, key lifecycle: [references/access-and-secrets.md](references/access-and-secrets.md)
- Upstream sync algorithm, guarantees, deployer install, troubleshooting: [references/upstream-sync.md](references/upstream-sync.md)

The generated security and sync files are adapted from taiwan-fin-hub (MIT); the generator also
writes `THIRD_PARTY_NOTICES.md` with its license.
