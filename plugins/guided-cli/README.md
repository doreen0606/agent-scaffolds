# guided-cli

A terminal interface that guides its user: every command says what happened, what to run next and
how to fix a failure. The plugin recommends what draws the interface and how it is translated,
generates that layer into your repository, and teaches the agent the screen patterns and the
terminal bugs that each new CLI otherwise meets one by one.

## What it does

Gives a CLI menus, prompts, boxes, progress, help and errors that work the same in every command,
and a check that runs against the finished program.

- **Use when:** you are building or improving a command line tool that people run by hand.
- **Not for:** web or mobile interfaces, shell themes, full-screen terminal applications, or
  packaging and publishing a CLI.

## Architecture

```text
 setting-up-guided-cli                     designing-guided-clis
 (once per repository)                     (each time a screen changes)
        │ scaffold.py                             │ rules, screens to copy,
        ▼                                         ▼ known terminal pitfalls
 ┌─ your repository ──────────────────────────────────────────────────────┐
 │                                                                        │
 │  your CLI ──▶ interface layer                                          │
 │               port: toolkit   python-stdlib │ library                  │
 │                               terminal_kit/ │ yours, such as Rich      │
 │                    │                                                   │
 │                    ▼ every text                                        │
 │               port: language  single        │ catalog                  │
 │                               in the code   │ locales/<language>.json  │
 │                                             │ tools/check_messages.py  │
 │                                                                        │
 │  tools/audit_cli.py ──▶ runs your CLI from outside: help, unknown      │
 │                         option, closed input, pipe, NO_COLOR, width    │
 │  .scaffolds/guided-cli.json   version, choices, file hashes            │
 └────────────────────────────────────────────────────────────────────────┘
```

`terminal_kit/` holds these parts:

| Name | Use it for |
| --- | --- |
| `run(main)` | The entry point: arrow keys in typed answers, one-line messages for Ctrl-C, closed input and unexpected errors |
| `UserError(problem, fix, command)` | An expected failure: what happened, what to do, the command that does it |
| `Parser` | `argparse` with aligned help, examples, and errors that name the help to read |
| `ask`, `confirm`, `select` | A typed answer, `[y/N]`, and an arrow-key menu; each stops with the flag to pass when there is no terminal |
| `section`, `box`, `done`, `warn`, `fail`, `next_step` | Stage headings, key facts, results, and the command to run next |
| `live.task(text)`, `live.print(line)` | One row per running task, safe to call from several threads |
| `width`, `clip`, `pad`, `wrap`, `short_path` | Text measured in terminal columns, so CJK text lines up |

## Decision path

The setup skill settles both questions from the request and the repository. When neither does, for
example after "make this CLI nicer", it asks and writes nothing until it has an answer.

```text
What should draw the interface?
├─ Python, no dependencies ───────────────────▶ toolkit=python-stdlib
│                                               generates terminal_kit/
└─ a terminal library, yours or a new one ────▶ toolkit=library
                                                generates no interface code
          ▼
Does the interface need one language or several?
├─ one ─────▶ language=single
└─ several ─▶ language=catalog
              one JSON file per language and tools/check_messages.py;
              with python-stdlib also terminal_kit/messages.py
```

| Decision | Choice | Because | Trade-off |
| --- | --- | --- | --- |
| Interface code | Copied into the repository, standard library only | The CLI installs without a new dependency, and the code can be read and tested there | Upgrades need a re-apply |
| Projects with a terminal library | Keep it and apply the same rules | Two libraries in one CLI give two looks | The fixes in the kit have to be checked against that library |
| Languages other than Python | The rules, the message check and the outside check, without a kit | The rules do not depend on the language, and mature libraries exist | More is written by the agent |
| Checking the result | A program that runs the CLI from outside | It works for every language and sees what a user sees | It cannot judge wording |
| Questions without a terminal | Stop and name the flag | Scheduled jobs and agents never hang | Every question needs a flag |
| Menus | Arrow keys on a terminal, typed numbers where the cursor cannot move | No library is needed | One choice at a time |
| Progress | On stderr, redrawn only on a terminal | Results on stdout stay clean for pipes | `2>/dev/null` hides progress |
| Translations | The source text is the key, one JSON file per language | Code stays readable, and other languages can load the same files | Rewording a message changes its key |

## Support matrix

| Port | Adapter | Status | Notes |
| --- | --- | --- | --- |
| toolkit | python-stdlib | verified | Python 3.10 or later; tested on 3.10 and 3.13 on macOS. Windows gets typed menus and is untested |
| toolkit | library | documented | Any language and terminal library; only the checks are generated |
| language | single | verified | Generates nothing |
| language | catalog | verified | Run with the Python kit; without it, the project loads the JSON files with its own code |

`verified`: run end to end. `documented`: written from known behavior, not yet run end to end.

## Install

Claude Code:

```bash
/plugin marketplace add doreen0606/agent-scaffolds
/plugin install guided-cli@agent-scaffolds
```

Codex, from a clone of this repository:

```bash
./install.sh --target codex guided-cli
```

## Usage

In the CLI's repository, ask the agent:

```text
Set up a guided interface for this CLI. No dependencies. English and Traditional Chinese.
```

The `setting-up-guided-cli` skill explains its choice per port and runs the generator. The same
steps by hand, from the target repository root, where `SKILL_DIR` is the installed
`setting-up-guided-cli` folder:

```bash
python3 "$SKILL_DIR/scripts/scaffold.py" options
python3 "$SKILL_DIR/scripts/scaffold.py" plan  --target . --use toolkit=python-stdlib --use language=catalog
python3 "$SKILL_DIR/scripts/scaffold.py" apply --target . --use toolkit=python-stdlib --use language=catalog
```

A small program with the kit, saved as `shelf.py` next to `terminal_kit/`:

```python
from terminal_kit import Parser, UserError, box, next_step, run, select


def main():
    parser = Parser(prog="shelf", description="A reading list", examples=["shelf add"])
    parser.add_argument("command", nargs="?", choices=["add", "publish"], help="what to do")
    parser.add_argument("--tag", choices=["work", "home"], help="tag for the new item")
    args = parser.parse_args()
    if args.command == "add":
        print(args.tag or select("Tag", [("work", "Work"), ("home", "Home")], flag="--tag"))
    elif args.command == "publish":
        raise UserError("Nothing to publish yet.", "Add an item first.", "shelf add")
    else:
        print(box("shelf", [("Items", "0 saved"), ("Folder", "~/notes")]))
        next_step("shelf add", "save the first item")


run(main, debug_variable="SHELF_DEBUG")
```

```text
$ python3 shelf.py
┌─ shelf ──────────────────────────────────────────────────────────────┐
│ Items   0 saved                                                      │
│ Folder  ~/notes                                                      │
└──────────────────────────────────────────────────────────────────────┘

Next  shelf add  save the first item

$ python3 shelf.py publish
✗ Nothing to publish yet.
  Add an item first.
  → shelf add
```

Check the program from outside, in any language. Name each subcommand whose `-h` to check with
`--command`, and with `--run` only commands that are safe to run, because they run for real:

```bash
python3 tools/audit_cli.py --run "publish" -- python3 shelf.py
```

With `language=catalog`, compare the message files with the code. `--source` is the language the
code is written in:

```bash
python3 tools/check_messages.py --source en --code .
```

Both exit 1 when they find a problem, so they can run in CI. Commit the generated files with
`.scaffolds/guided-cli.json`. To improve screens later, ask the agent in your own words, for example
"users do not know what to do after sync"; it loads the `designing-guided-clis` skill.

## Security model

- **What runs:** `audit_cli.py` executes the program you name, with your permissions. `HOME` and the
  `XDG_*` folders point to an empty temporary folder, which hides your settings from it but does
  not contain it: a `--run` command can still change files or use the network.
- **Untrusted input:** the message files are read as data and formatted with values from the code.
  Give `tr()` a fixed message and pass user text as a value, because a message is a format string.
- **Files:** the generator writes only inside the target repository and refuses to overwrite files
  it did not write. A language name selects only a file that exists in `locales/`.
- **Secrets:** none are needed. With the debug variable set, a traceback can show local paths.
- **Network:** nothing in the generated files uses it.

## Evaluation

- **Behavior evals** (2026-12-25, sonnet as the agent): setup 4/16 without the skill and 16/16 with
  it, including a request that gives no clue; design 20/28 without and 27/28 with. Results vary
  between runs. Details are in `evals/setting-up-guided-cli/baseline.md` and
  `evals/designing-guided-clis/baseline.md`.
- **Trigger evals:** 38 of 38 queries routed correctly in one run each (19 per skill).
- **Trial:** the generated kit with `language=catalog` was applied to an empty folder, the example
  above was installed as a command and used in a terminal in English and Traditional Chinese, and
  both checks passed. It has not been tried on a published CLI.

## Limitations

- The kit is for commands that print and ask, not for full-screen applications.
- `terminal_kit/` is generated at the root of the target folder. A packaged CLI has to list it in
  its build configuration.
- Menus choose one value. There is no multiple choice and no search.
- The outside check does not press keys in menus and does not judge wording.
- `check_messages.py --code` reads Python only. For other languages it compares the files with each
  other.
- Right-to-left scripts and emoji joined from several characters are not measured exactly.
