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

## AI agents with tools

A step, script or config that starts an AI agent with tools runs on whatever the agent reads.
Text in a diff, an issue, a comment, a commit message or a fetched page can steer it, so treat
every tool it may use as reachable by the author of that text. Telling the agent to ignore
instructions does not limit it; its permissions do.

For each agent step, list its grants before judging any of them:

1. **Reads:** which untrusted text, and can it read outside the checkout (`/proc/self/environ`, home folder)?
2. **Writes:** which paths? A write tool with no path means every file.
3. **Runs:** which commands, and what do their wildcards allow?
4. **Holds:** which secrets or write tokens are in the step's environment or on disk?
5. **Sends:** network access, or output that is posted, uploaded or used by a later step?

Then check the grants together. Each of these is a finding although every rule looks harmless alone:

| Combination | What goes wrong | Safe |
| --- | --- | --- |
| Can write a file it can also run: write without a path plus `python3 scripts/*`, `npm run *`, `make`, a test runner | The agent rewrites the script, then runs it: arbitrary code with the step's secrets | Writes limited to an output folder; exact commands without wildcards |
| A "read-only" command with free arguments: `git diff *`, `git log *`, `git show *` (`--output=FILE`), `find *` (`-exec`, `-delete`), `sort *` (`-o`) | It writes or runs, which opens the row above | The exact command, or the data prepared in an earlier step |
| Reads anywhere plus a secret in the step, plus any output others can see | The secret ends up in the comment, artifact or log | Reads limited to the checkout; secrets kept out of subprocesses |
| A later step runs or trusts files the agent could change | The agent's edits run with that step's permissions | A separate job that checks out trusted code and validates the output |
| Paths the job treats as its own (output folder, rules, agent instruction files in any folder) can come from the pull request | Planted files or links replace them | Delete or restore them from the base branch before the agent starts |
| The diff the agent reads is made with the pull request's `.gitattributes` | `*.py -diff` hides the changes | `git --attr-source=<base>` |
| Permission checks skipped, or a shell allowed without limits | All of the above | An allowlist |

Report one finding per agent step, at the line that grants the tools, and name the untrusted
text, the grants that combine and what they reach. An agent that writes only to its output folder
and runs only exact commands is not a finding.

## Severity

- An agent step that reads text other people write and can run code of its own making is **blocking** when it holds a secret or a write token.

- **Blocking:** exploitable with input an outsider controls, or a secret exposed.
- **Should fix:** unsafe pattern whose input is controlled today only by the user, but the code would be reused.
- Do not report a pattern whose input is a constant or comes only from the program itself.
