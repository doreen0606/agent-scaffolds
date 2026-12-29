---
name: designing-guided-clis
description: Rules, screen patterns and known terminal bugs for command line tools whose users always know what happened and what to run next. Covers interactive menus and prompts, next steps, error messages, color and boxes, progress of long or parallel work, command and flag names, help text and translations. Use when writing, improving or reviewing the output, prompts, errors, help or commands of a CLI, or when arrow keys print ^[[C, borders misalign with CJK text, a command hangs without a terminal, or users do not know what to do after a command. Not for web or mobile interfaces, shell or editor themes, using an existing command, or bugs unrelated to what the CLI shows.
---

# Designing guided CLIs

A user should be able to run the bare command, follow what it prints, and never need the source
code. Read the whole CLI first, then work through the five parts below for every command, `-h`
included. Improving one screen and leaving the others plain reads as a broken product.

Use the terminal library the project has. If the repository has `terminal_kit/`, use it: it
already implements the parts marked (kit). Otherwise write the few helpers needed, without adding
a dependency unless the user agrees.

Before writing prompts, menus, progress or width code, read
[references/pitfalls.md](references/pitfalls.md): symptoms, causes and fixes. For the wording and
layout of each kind of screen, copy from [references/screens.md](references/screens.md).

## 1. Every command ends with the next one

- **The bare command** shows the current state (counts, language, folder), the one command to run
  next, and the commands grouped by stage. It is a screen, not an argument error.
- **Each command** ends with what changed, where the result is, and the next command, complete with
  its flags. The next step depends on the state: "nothing to publish, confirm 3 items first".
- **Batches do the possible part.** Handle every item that is ready, then list the others by number
  and title, each with its reason, and the command that unblocks them. A count alone sends the user
  searching. One blocked item never stops the others.

## 2. Errors say how to continue

Every expected failure prints three things: **what happened, what to do, the exact command**.

- Cover at least: missing setup, missing or malformed file, missing external program, not signed in,
  nothing to do, number out of range, another copy running, closed input, Ctrl-C, unexpected error.
  No traceback, `Errno` or "exited with status 1" by default; one environment variable shows the
  traceback for bug reports.
- **Check before spending.** Look for every external program, account and file the command needs
  before the first slow or paid step, and offer an alternative the user may have.
- **Save as you go.** Store finished items as they complete, validated, so running the same command
  again continues. Say so in the error: "4 of 7 are saved; run `x sync` to continue". Retrying
  failed items is the default behavior, not a flag.
- **Keep the evidence.** Save the raw reply of a failed external call and print its path. Name the
  stage and the item, and include the reason the other program gave.
- Say whether settings or data changed. Report the failures of this run, not of earlier ones.

## 3. Questions state their consequence

- **Say what Enter does, with the value:** "Press Enter to keep ~/notes", never only "folder:".
- Offer a menu when the answers are known; ask for typing only when they are not. Mark the current
  or default choice. `q` or Esc goes back. (kit)
- Before something costly or irreversible, ask `[y/N]` with the number of items and the cost.
- **No terminal, no question.** With piped input, stop at once with a message that names the flag
  that answers it. Every question has such a flag. (kit)
- Waiting for the user, such as for a sign-in, checks and asks again; Enter does not end the program.
- Remember the answer. Show items as separate blocks: number, source, text, current decision, then
  the actions. Let one action confirm a whole group.

## 4. Color and shape carry meaning

- One meaning per color: green done, yellow attention, red failed, cyan for what to type or choose,
  dim for detail. Pair each with a symbol (`✓ ! ✗`), because color may be off. (kit)
- One heading per stage of a long command. A box only for key facts or a decision; a box around
  everything highlights nothing.
- Long work shows the stage, `[2/7]`, a short excerpt of the item and the elapsed time. Parallel
  work gets one row per running item. (kit)
- Hide internals (ids, hashes, raw token counts, "unknown") unless `--verbose` is given.
- Results go to stdout; progress, warnings and errors go to stderr.

## 5. Short commands and plain words

- **Give the program a short name.** When the repository runs it as `python3 shelf.py`, add the entry
  point in this change: `shelf = "shelf:main"` under `[project.scripts]` in `pyproject.toml`, or `bin`
  in `package.json`, with the install command in the README. Help, errors and docs print that name.
- Name a command after what the user gets. Two commands a user cannot tell apart become one.
- Name a flag after what it allows: `--allow-redraft`, not `--yes`. Offer `--limit N` to try a small
  part first.
- One word per concept in every message, menu, flag and document; no words from the implementation.
- Numbers start at 1. Before the first release, rename without aliases.
- Every command's `-h` has a sentence per option and examples that run.

## Several languages

One setting switches messages, help and errors. Resolve it before the parser is built. Translate
when displaying; stored values stay the same in every language. Check in CI that no message is
missing or unused and that placeholders match.

## Finish

1. Update the README commands in the same change, and test that each documented command parses.
2. Run the outside check: `python3 tools/audit_cli.py --command <name> --run "<safe command>" -- <program>`,
   where `<program>` is the installed name or, for example, `python3 shelf.py`. Without `tools/audit_cli.py`, use `core/audit_cli.py`
   of this skill's plugin, two folders above the skill's folder.
3. Try each menu in a real terminal: arrow keys, Esc, Ctrl-C, a narrow window, a CJK title.
4. In the reply, show the main screens as they look, and name what was not run.
