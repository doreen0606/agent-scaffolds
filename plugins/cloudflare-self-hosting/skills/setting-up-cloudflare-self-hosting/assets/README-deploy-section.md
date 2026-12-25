## Deploy your own copy

Requires a free [Cloudflare account](https://dash.cloudflare.com/sign-up) and a GitHub account.

[![Deploy to Cloudflare](https://deploy.workers.cloudflare.com/button)](https://deploy.workers.cloudflare.com/?url=__UPSTREAM_REPO_HTTPS_URL__)

1. **Deploy.** Click the button and authorize Cloudflare on GitHub. On the form, replace
   `CONFIG_ENCRYPTION_KEY` with the output of `openssl rand -hex 32` and save it in a password
   manager. Leave `TEAM_DOMAIN` and `POLICY_AUD` as they are for now.
2. **Lock it down.** Workers & Pages → your Worker → Settings → Domains & Routes → enable
   Cloudflare Access on the `workers.dev` URL (Public → **Restricted**).
3. **Connect the app to Access.** Copy **Audience (aud)** into the `POLICY_AUD` secret and the
   origin of the **JWKs URL** (e.g. `https://yourteam.cloudflareaccess.com`) into `TEAM_DOMAIN`,
   under Settings → Variables and secrets. Until you do, the API rejects every request.
4. **Verify.** Open the Worker URL in a private window: you must see the Access login first.

### Updates (one-time setup)

The button does not copy `.github/workflows`. In your new repository, create
`.github/workflows/sync-upstream.yml` with the contents of `deploy/github/sync-upstream.yml`, and
allow Actions to write (Settings → Actions → General → Workflow permissions). It merges upstream
daily without force-pushing and stops on conflicts.

Enabling updates means **trusting this upstream repository with your deployment**: merged code
redeploys automatically and can read your encryption key and data. If you prefer to review
first, delete the `schedule:` block and run the workflow by hand after reading the changes.

### Security model

- Cloudflare Access is the login. The Worker also verifies the Access JWT (signature, issuer, audience, expiry) on every API call.
- Stored credentials are AES-GCM encrypted with `CONFIG_ENCRYPTION_KEY`; the database only holds ciphertext.
- Losing or changing `CONFIG_ENCRYPTION_KEY` makes stored credentials unreadable. Key rotation is not supported.
