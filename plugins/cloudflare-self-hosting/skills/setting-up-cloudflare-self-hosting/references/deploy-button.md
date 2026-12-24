# Deploy to Cloudflare button: what it does and what the repo must provide

## Contents

- What the button does
- What it does not do
- Config rules (wrangler.toml)
- The deploy form (package.json `cloudflare.bindings`)
- Resources the button does not create
- Generate-once secrets
- Local development and private overrides
- Demo deployments
- README flow for deployers
- Troubleshooting

## What the button does

`https://deploy.workers.cloudflare.com/?url=<public GitHub/GitLab repo URL>`:

1. Copies the repo into a **new repository in the deployer's Git account**. The copy has fresh
   history and no link to upstream.
2. Reads the root `wrangler.toml|json|jsonc`, then **creates the bound resources by name** in the
   deployer's account. Per Cloudflare's docs (checked 2026-12-22) that covers KV, D1, R2,
   Hyperdrive, Vectorize, Secrets Store, Durable Objects, Workers AI and Queues.
3. Shows a form: `[vars]` from the Wrangler config, plus **secrets read from
   `.dev.vars.example` (or `.env.example`)**. Field help text comes from
   `package.json` → `cloudflare.bindings.<NAME>.description` (inline Markdown allowed).
   Everything in `.dev.vars.example` is offered to every deployer, so dev-only flags must not live there.
4. Connects **Workers Builds** to the new repo, so every push to `main` rebuilds and redeploys.
   It runs the `build` and `deploy` npm scripts, or `wrangler deploy`.

## What it does not do

| Gap | Consequence | Fix |
| --- | --- | --- |
| Does not copy `.github/workflows` (observed by taiwan-fin-hub; the docs don't mention workflows) | Deployed copies never get updates | Ship the workflow at `deploy/github/` and tell deployers to install it ([upstream-sync.md](upstream-sync.md)) |
| Provisions resources **only at first deploy**; later pushes are just rebuilds | A copy that updates to a version adding a new Queue fails with "Queue does not exist" | A `prebuild` hook that creates missing resources inside Workers Builds (`scripts/prepare-build.mjs`, written with `provisioning=deploy-script`) |
| Does not enable Cloudflare Access | The `workers.dev` URL is public | App fails closed until Access is configured, plus a README step to switch the URL to Restricted |
| Does not let a field stay empty | Deployers must type something into fields they can't fill yet | Pre-fill with non-sensitive placeholders the app treats as "not configured" |

## Config rules (wrangler.toml)

Commit only what is identical for every deployer:

- **Never commit** `account_id`, `database_id`, KV `id`, R2 bucket ids tied to your account,
  `routes` on your own zone, or any secret. The button resolves bindings by name, so an id
  pointing at *your* account breaks the deploy for everyone else and leaks your resource layout.
- **Never put secrets in `[vars]`.** `[vars]` are plain text in the repo and the dashboard.
  Secrets are Worker secrets, collected by the form.
- `preview_urls = false`. Preview hostnames are extra public URLs that the Access app on the
  `workers.dev` hostname may not cover.
- Serve the frontend from the same Worker (`assets = { directory = ..., binding = "ASSETS" }`),
  so one Access application protects both UI and API.

Your own deployment uses a gitignored `wrangler.private.toml` with the real ids:
`wrangler deploy --config wrangler.private.toml`.

## The deploy form (package.json `cloudflare.bindings`)

Every value the deployer must enter gets a description. A good description says:

1. What the value protects.
2. **That the default must be changed**, and how to generate it: `openssl rand -hex 32`.
3. What breaks if it is changed or lost later ("stored credentials become unreadable").
4. For values that are only known after the first deploy (Access team domain, AUD): "leave the
   placeholder for now, set it after enabling Access", and that the app refuses requests
   until then.

Placeholders must be **obviously fake and harmless**: `https://placeholder.invalid`
(`.invalid` never resolves) and `temporary-placeholder`. Code must treat them as unset;
`access-auth.ts` does, via `PLACEHOLDER_VALUES`.

Describe bindings too (`DB`, `AI`, `BROWSER`, queues): the form shows them, and a one-line
purpose helps the deployer judge cost.

## Resources added after the first deploy

The button provisions what exists when someone first deploys. An upstream update that adds a
Queue (or another resource) reaches existing copies as a plain rebuild, with no provisioning.
Create missing resources idempotently in a build hook. Workers Builds sets `WORKERS_CI=1`:

```json
"scripts": { "prebuild": "node scripts/prepare-build.mjs" }
```

`ensureQueueExists` in `scripts/deploy.mjs` (written with `provisioning=deploy-script`):

- **inspect → create if missing → re-inspect on failure.** Two builds can race, and "already exists" is success.
- **Any other inspect error stops the build.** Never create blindly; an auth error must not look like "missing".
- The Workers Builds API token needs account-level **Queues Read + Queues Edit**. Say so in the error message and the docs.

## Generate-once secrets

Some secrets are generated, not typed: VAPID keys for Web Push, signing keys. Rules:

- **Generate only on the first deploy,** when the Worker or the secret group does not exist.
- **Never rotate automatically.** Rotation silently breaks existing push subscriptions and signatures.
- **A partial group** (only one key of a pair) **aborts the deploy** with instructions. Don't regenerate half a pair.
- **Pass values via a temp file with mode 0600** (`wrangler deploy --secrets-file`) and delete it in `finally`. Never put them on argv (visible in `ps`) or in logs.

## Local development and private overrides

- `.dev.vars.example` (committed) holds placeholders. `.dev.vars` (gitignored) holds real local values.
- `wrangler.local.toml.example` can point dev at a separate **dev** D1 with `remote = true`. Warn
  in the README never to point it at production data.
- `.gitignore`: `.dev.vars`, `.dev.vars.*`, `!.dev.vars.example`, `.env*`, `wrangler.private.toml`,
  `wrangler.local.toml`, `.wrangler/`.

## Demo deployments

A public read-only demo skips Access only when **both** `DEMO_MODE=true` **and** the app's
`isDemoData(env)` check (passed to `accessGate`) confirm the bound database holds demo data,
e.g. a marker row written only by the demo seed script. With the flag alone the gate behaves
normally. Run demos as a separate Worker with a demo-only database. The gate allows only
GET/HEAD/OPTIONS, and scheduled jobs should no-op. Keep `DEMO_MODE` out of `.dev.vars.example`.

## README flow for deployers

Use `assets/README-deploy-section.md`. The order matters:

1. **Deploy:** generate the key and leave the placeholders.
2. **Restrict:** enable Access on the `workers.dev` URL.
3. **Connect:** copy the AUD and team domain into the secrets.
4. **Verify:** a private window must show the Access login first.
5. **Updates:** the one-time workflow install.
6. **Security model:** in three bullets, including "losing the key = re-enter credentials".

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| Build: `Queue "x" does not exist` (after an update) | The update added a Queue; there was no prebuild hook | Add `prepare-build.mjs` |
| Build: Queue create `permission denied` | Builds token lacks Queues Edit | Add account-level Queues Read/Edit to the token |
| Deploy uses the wrong database | `database_id` committed | Remove it; use `wrangler.private.toml` for your own |
| Every API call returns 503 `NOT_CONFIGURED` | Placeholders still set (working as designed) | Finish the Access steps |
| 401 after setting secrets | AUD or team domain copied wrong, or the wrong Access app | Re-copy from the Access application. Team domain = JWKs URL origin |
