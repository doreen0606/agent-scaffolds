# Writing for readers outside the project

READMEs, SKILL.md files and generated docs are read by people and agents who were not part of
the work. Write for them.

- **State the current design as fact.** Reasons go in the Decision path ("X because Y, at the
  cost of Z"). How the design changed over time goes in commits and pull requests, never in docs.
  The validator rejects phrases such as `originally`, `used to`, `no longer`, `for now`,
  `we decided`, `原本`, `後來改`, `暫時`.
- **One term per concept.** Pick a word, define it once, and use only that word. If a plugin
  generates files into a target repo, call them the same thing on every page.
- **No placeholders or TODOs** in anything that ships.
- **Every command is complete and runnable** as written, with its flags and working directory.
- **Docs match the code.** When an option, file name or default changes, the docs change in the
  same commit.
- **Name a source only when a reader can open it.** Describe a practice without citing private
  or internal repositories.

A phrase quoted in inline code, like `used to`, is an example and is not flagged.
