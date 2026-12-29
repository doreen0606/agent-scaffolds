---
name: setting-up-guided-cli
description: Sets up the interface layer of a command line tool in a repository, choosing what draws it (a generated dependency-free Python kit or a terminal library) and whether it speaks one language or several, then generating the files, a check that runs against any CLI, and a lock file. Also switches, upgrades or checks an existing setup. Use when asked to add or scaffold menus, prompts, colors, boxes, progress, helpful errors or translations for a CLI as a whole, or a CI check of its help and errors. Not for web or mobile interfaces, shell prompt themes, packaging or publishing a CLI, one-off scripts, or explaining how to use an existing command.
---

# Setting up guided-cli

This skill recommends an interface layer for a CLI and then generates it. It never writes the
generated files by hand: `scripts/scaffold.py` writes them, records them in
`.scaffolds/guided-cli.json`, and refuses to overwrite files someone edited.

Run the script from the target repository root, with the path of this skill's folder:
`python3 <this skill's folder>/scripts/scaffold.py <command>`. Run each call as its own command
with the literal path, not chained with `&&` or `;` and not through a shell variable:
permission rules match only the plain command.

## Workflow

```
- [ ] 1. Inspect the target repo
- [ ] 2. List the options
- [ ] 3. Decide every port: from the request and the repo, or by asking
- [ ] 4. Show the plan, then apply it
- [ ] 5. Connect the CLI, or say what is left to connect
- [ ] 6. Hand over
```

1. **Inspect the target repo.** Find the CLI's entry point, its language and version, the terminal
   libraries it imports, existing message files, and `.scaffolds/guided-cli.json`.
2. **List the options.** Run `scaffold.py options`. For each port it prints what the port is
   `decided by`, the question to ask otherwise, and an `answer` per adapter.
3. **Decide every port, asking when nothing decides it.**
   - A port is decided only by its `decided by` line or by an existing lock file. A default is not
     a decision: "make this CLI nicer" on a Python CLI with plain `print()` leaves both ports
     undecided.
   - Ask about all undecided ports in one message, in the language the user wrote in: each
     question, then every `answer`. Mark one answer of each question as recommended and give the
     reason. Use the runtime's question tool when it has one; otherwise ask in the reply.
   - Then stop and wait. Change nothing and do not run `apply` until the user answers. When the
     user says to choose for them, take the recommended answers.

   | The repository or the request shows | toolkit |
   | --- | --- |
   | Python, and the request or the README says "no dependencies" or "standard library only" | `python-stdlib` |
   | A terminal library is already imported, or the request names one | `library` |
   | Not Python | `library` |

   | The request or the repository shows | language |
   | --- | --- |
   | One interface language | `single` |
   | Two or more languages, or existing message files | `catalog` |
4. **Plan, then apply.** Run
   `scaffold.py plan --target . --use toolkit=<id> --use language=<id>`, show the result, then run
   the same command with `apply`. When the request or the user's answers decided every port, apply
   without asking again. If the plan lists conflicts, show them and ask; use `--force` only with
   the user's approval.
5. **Connect the CLI.** Follow the `designing-guided-clis` skill for what each screen says. When the
   request is to set up the interface, change the CLI to use it; when it is only to generate the
   files, list the places to change instead.
   - `python-stdlib`: replace `ArgumentParser` with `Parser`, `input()` with `ask`, `confirm` or
     `select`, expected failures with `raise UserError(problem, fix, command)`, and the last line
     with `run(main)`. Import from `terminal_kit`; a packaged CLI also lists `terminal_kit` in its
     build configuration.
   - `library`: use the libraries the project has, by name, and add no second one. When it has none,
     agree on one with the user before adding it.
   - `catalog`: write one `locales/<language>.json` per language. With the Python kit, wrap each
     message in `tr()` from `terminal_kit.messages` and call `set_language()` before the parser is
     built. In other languages, load the same files with the project's own code.
6. **Hand over.** Start the final reply with one line per port:
   ```text
   toolkit ── <what the user said or the repo showed> ──▶ <adapter> (<status>): <why>
   language ─ <what the user said or the repo showed> ──▶ <adapter> (<status>): <why>
   ```
   For `library`, name the libraries that stay and say why. Then give the check with this CLI's
   real commands, for example
   `python3 tools/audit_cli.py --command add --run list -- python3 shelf.py`, and for `catalog`
   also `python3 tools/check_messages.py --source <language of the code> --code .` (without
   `--code` when the CLI is not Python). Say which of them were run. Tell the user to commit the
   generated files with `.scaffolds/guided-cli.json`.

## Changing an existing setup

- **Switch:** `apply --use <port>=<new>`. Files only the old adapter needed are removed unless
  someone edited them.
- **Upgrade:** `apply` with the choices recorded in the lock file, from the newer plugin.
- **Check:** `scaffold.py check --target .` lists generated files edited by hand.

## Rules

- Generated files are changed in the plugin, then re-applied; never patch the generated copy. To
  reword or translate the kit's own texts, pass a function to `set_translator()`.
- Name only safe commands in `--run`: the check executes them for real.
