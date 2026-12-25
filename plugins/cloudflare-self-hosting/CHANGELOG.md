# Changelog

## 0.1.0

- Generates Cloudflare Access JWT verification, an API gate that fails closed, and AES-GCM encryption for stored credentials, with their tests.
- The generated sync workflow pins its action to a full commit sha.
- The setup skill asks how deployed copies get later versions, and whether the app needs a Queue or generated keys, when the request and the repository do not show it. It writes nothing before the answer.
- Updates adapters: `github-actions` (scheduled three-way sync workflow under `deploy/github/`), `manual`, and `none`.
- Provisioning adapters: `deploy-script` (creates missing Queues and generate-once keys) and `none`.
- An audit script lists what still blocks a public Deploy button.
- The setup and audit scripts do not follow paths or links that lead outside the target repository.
