# User-facing documentation pass

Applies to text an outside user reads: README files, quick starts, help and error messages,
CLI `-h` text, user guides, release notes meant for users. Engineering notes for maintainers
(architecture docs, ADRs, code comments) may explain design; they still must not narrate history.

The reader wants to know what the tool does and what to type. They were not in the meeting.

## Decision history and process noise

Report sentences that describe how the project got here instead of what is true now:

- Plans that were dropped, options compared, dates of discussions, "originally", "we first tried", "after discussion", "for now"
  - zh: 原本、原先、本來打算、討論後決定、後來改成、目前先這樣、暫時、先前的…已移除、改版說明
- References to issues, PRs, meetings or people as the reason for current behavior ("see issue #12 for the discussion")
- TODO, FIXME, "to be decided", open questions (zh: 之後再決定、待確認、TBD)
- Changelog text ("v2 removes review") inside a usage guide. Removed commands belong in release notes, not in steps a new user follows.

Fix: delete the sentence, or keep only the current fact it implies. "Search uses grep" not
"we planned FTS but chose grep after the 12/3 discussion".

A reason that explains current behavior is a fact, not history: "Notifications are sent once,
because resending creates duplicate notes." Keep it.

## One term per concept

1. Find the project's term list first: a glossary or terms table in CONTRIBUTING.md, AGENTS.md,
   CLAUDE.md, an engineering guide, or docs/. It is authoritative.
2. List every noun the changed docs use for each concept (the object a command produces, each
   command's action, each state). Two different words for one thing is a finding even without a
   term list; pick the word the rest of the docs use most.
3. Report each occurrence separately with its line, the word used and the word to use.
4. Code identifiers, settings keys and file names keep their names when the term list says so.
   Report them only when user-visible text shows them as if they were a separate concept.

Common drift: preview / draft / trial; review / confirm / approve; sync / import / collect;
zh: 預覽／試稿／草稿、審閱／確認／驗收、發布／發佈／匯出.

## Docs that do not match the code

- Commands, options, defaults, file paths or output that the code does not have (check the parser and the messages)
- Steps that leave out a required option or a prerequisite
- Jargon or internal names the reader cannot find or run ("pilot flow", stage codenames): define it in one sentence or replace it with the command
- Examples that would fail if copied: placeholders inside commands, wrong flag order
