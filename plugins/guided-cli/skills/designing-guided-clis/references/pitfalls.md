# Terminal pitfalls

Symptom, cause and fix. The parts marked (kit) are handled by the generated `terminal_kit/`.

## Contents

- [Typing and menus](#typing-and-menus)
- [Color and width](#color-and-width)
- [Without a terminal](#without-a-terminal)
- [Progress and parallel work](#progress-and-parallel-work)
- [Failures and continuing](#failures-and-continuing)
- [Data and files](#data-and-files)
- [Languages](#languages)
- [Tests](#tests)

## Typing and menus

| Symptom | Cause | Fix |
| --- | --- | --- |
| Arrow keys print `^[[C` and typed text cannot be edited | Python's `input()` edits lines only after `readline` is loaded | `import readline` at startup inside `try/except ImportError`; Windows has no such module (kit) |
| With a colored prompt, the cursor jumps or long input overwrites the prompt | readline counts escape codes as columns | Wrap each code: `\001\033[36m\002` … `\001\033[0m\002` (kit) |
| After Ctrl-C in a menu, the shell shows no typed text | The terminal stays in the menu's mode | Restore the saved `termios` state in `finally` (kit) |
| Ctrl-C does nothing in a menu | Raw mode swallows it | Use `tty.setcbreak`, not `tty.setraw` (kit) |
| Arrow keys work in one terminal only | Some send `ESC [ A`, others `ESC O A` | Accept both; also `j` and `k` (kit) |
| A menu leaves old rows on the screen | A long label wrapped to two rows, or the list is taller than the window | Clip each label to the width, and scroll the list to the height (kit) |
| Enter after a sign-in ends the program | The program reads the page once and gives up | Go to the needed page, check, say what is missing and ask again; `q` cancels |

## Color and width

| Symptom | Cause | Fix |
| --- | --- | --- |
| `[36m` in files and logs | Color is always on | Color only when that stream is a terminal, `NO_COLOR` is unset and `TERM` is not `dumb`; decide for stdout and stderr separately (kit) |
| Box borders and columns shift on Chinese, Japanese or Korean lines | `len()` counts characters; these take two columns | Sum `2 if unicodedata.east_asian_width(c) in "WF" else 1`, combining marks 0, and use it for padding, clipping and wrapping (kit) |
| `textwrap` cuts CJK text badly | It breaks only at spaces | Break anywhere in CJK text and keep ASCII words and paths whole (kit) |
| Every menu row is only `…` in a container | The terminal reports 0 columns | Treat 0 as 80 columns and 24 rows (kit) |
| A path splits across a box | Long home folder | Show the home folder as `~` (kit) |
| `UnicodeEncodeError` on `✓` or a border | An ASCII-only locale | `sys.stdout.reconfigure(errors="replace")` at startup (kit) |

## Without a terminal

| Symptom | Cause | Fix |
| --- | --- | --- |
| A scheduled job or an AI agent hangs | The command waits for an answer | Check `sys.stdin.isatty()` before each question and stop with the flag that answers it (kit) |
| `EOFError` traceback | Input closed during `input()` | Catch it once in the entry point and print one line (kit) |
| `BrokenPipeError` with `\| head` | The reader closed first | Catch it, point stdout to `os.devnull`, exit 0 (kit) |
| A script treats a failure as success | Errors exit 0 or go to stdout | Exit non-zero and write to stderr |

## Progress and parallel work

| Symptom | Cause | Fix |
| --- | --- | --- |
| Rows of parallel tasks overwrite each other | Several threads write | One lock around every write; finished lines print above the live rows (kit) |
| A new "still running" line every few seconds | Progress printed as a log | Redraw one row per task on a terminal; elsewhere print one line at the start and one at the end (kit) |
| The user cannot tell which part is slow | Different stages under one heading | A heading and a count per stage |
| `shelf list > file` contains progress | Progress on stdout | Progress on stderr (kit) |

## Failures and continuing

| Symptom | Cause | Fix |
| --- | --- | --- |
| `Errno 2` after minutes of work | An external program is missing | `shutil.which()` for every program the run needs, before the first request |
| "Invalid array", "exited with status 1" | An internal check printed as is | Say which stage and item failed, the other program's reason, what to change, and the command that continues |
| The same bad answer on every run | An invalid reply was cached | Validate first, store after; treat a stored invalid entry as absent |
| Paid work is lost on failure | Results saved once, at the end | Save each item when it finishes |
| A trial with `--limit 5` hides older items later | The limited run moved the "seen until here" marker | Move the marker only after a full run |
| A run refuses a reply over a line break | Quotes compared character by character | Compare with whitespace normalized |
| `Errno 35` or a database lock | A second copy is running | Take a non-blocking lock; say that another command is using the folder and to retry afterwards |
| A long browser traceback | A library was upgraded without its browser, or the profile is open elsewhere | Recognize both and print the install command or what to close |

## Data and files

| Symptom | Cause | Fix |
| --- | --- | --- |
| One note overwrites another | Two titles give the same file name, for example by letter case | Compare the final file names, ignoring case, and merge or refuse |
| "File name too long" with a CJK title | The limit is 255 bytes, and these characters take three | Cut by encoded bytes, not characters |
| Settings vanish after a fresh clone | They are stored in the repository | Keep settings in `$XDG_CONFIG_HOME` or `~/.config/<name>`, and print the folder in use |
| `pip install -e .` asks for `setup.py` | The pip is older than 21.3, as in a new Python 3.10 environment | Put `python3 -m pip install --upgrade pip` before the install command in the README |
| Drafts show up among finished files | Both go to one folder | Keep drafts in the tool's own folder; only publishing writes to the user's folder |

## Languages

| Symptom | Cause | Fix |
| --- | --- | --- |
| Help stays in the default language | The parser was built before the language was known | Read the flag and the saved setting first, then build the parser |
| Some labels never change | A module-level table was translated once, at import | Translate on each read (kit: `Labels`) |
| Switching the language breaks saved data | Translated text was stored | Store a stable value, translate it for display, accept both as input |
| One word needs two translations | The same text is a heading and a placeholder | Give each its own message |
| A translation raises `KeyError` | Its placeholders differ from the source | Compare placeholders in a test |

## Tests

| Symptom | Cause | Fix |
| --- | --- | --- |
| Menus are untested | They need a terminal | Pass the key reader and the writer as arguments, and test the terminal mode once with `pty.openpty()` |
| Tests pass alone and fail together | The language is a global | Restore it with `addCleanup` |
| Documented commands do not exist | Docs and parser drift apart | Parse every command in the docs and in the help examples with the real parser |
