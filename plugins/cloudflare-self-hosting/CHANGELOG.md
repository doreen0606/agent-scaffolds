# Changelog

## 0.1.0

- Generates Cloudflare Access JWT verification, an API gate that fails closed, and AES-GCM encryption for stored credentials, with their tests.
- The generated sync workflow pins its action to a full commit sha.
- Updates adapters: `github-actions` (scheduled three-way sync workflow under `deploy/github/`), `manual`, and `none`.
- Provisioning adapters: `deploy-script` (creates missing Queues and generate-once keys) and `none`.
- An audit script lists what still blocks a public Deploy button.
