# Security pass

Trace each value the change reads from outside the program to where it is used. A finding needs
both ends: where the value comes from, and the line that uses it unsafely.

## Untrusted sources

- Content fetched from the web, saved posts, scraped pages, uploaded or synced files, titles and filenames derived from them
- Model replies, CLI tool output, environment variables set by CI for pull requests
- Pull request titles, bodies, branch names and comments (in CI workflows)
- Command-line arguments and config files only when another person or program can set them

## Sinks to check on changed lines

| Sink | Unsafe | Safe |
| --- | --- | --- |
| Shell | `os.system`, `subprocess(..., shell=True)`, backticks, f-strings into a command | an argument list without a shell; `--` before user paths |
| SQL | string formatting into a query | parameters (`?`, `%s` with args) |
| Paths | joining an untrusted name without checking it stays inside the folder | `resolve()` then check the parent; reject `..` and absolute names |
| Deserialization | `pickle`, `yaml.load` without `SafeLoader`, `eval`, `exec` | `json`, `yaml.safe_load` |
| HTML / Markdown output | untrusted text into HTML or links without escaping | escaping, or an allowlist of URL schemes |
| Network | URLs built from untrusted input (SSRF), `verify=False`, plain `http://` for credentials | fixed hosts, TLS verification on |

## Secrets

- A secret in source, fixtures or docs. A value that looks obviously fake (`FAKE`, `test`, `example`, all zeros) in tests is not a finding.
- A secret written to logs, error messages, exceptions, receipts or saved model prompts. Report the exact line and name the variable.
- A new setting that stores a credential in plain text where the project already encrypts or uses a keychain.

## CI workflows

- `pull_request_target` or `workflow_run` that checks out or runs the pull request's code: that code runs with the base repository's secrets.
- `${{ github.event.* }}` text (titles, bodies, branch names) expanded inside `run:`: pass it through `env:` instead.
- `permissions:` wider than the job needs; third-party actions pinned to a moving tag where the project pins by SHA.

## Severity

- **Blocking:** exploitable with input an outsider controls, or a secret exposed.
- **Should fix:** unsafe pattern whose input is controlled today only by the user, but the code would be reused.
- Do not report a pattern whose input is a constant or comes only from the program itself.
