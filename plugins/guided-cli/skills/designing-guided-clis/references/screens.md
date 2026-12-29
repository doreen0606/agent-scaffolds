# Screens to copy

Replace the words, keep the parts and their order. `shelf` is a reading-list tool.

## Contents

- [The bare command](#the-bare-command)
- [A setup question](#a-setup-question)
- [A menu](#a-menu)
- [One item to review](#one-item-to-review)
- [Long work](#long-work)
- [A question about cost](#a-question-about-cost)
- [An error that continues](#an-error-that-continues)
- [The end of a command](#the-end-of-a-command)
- [Help of one command](#help-of-one-command)

## The bare command

```text
┌─ shelf ──────────────────────────────────┐
│ Items      12 saved, 3 to confirm        │
│ Notes      4 published                   │
│ Folder     ~/notes                       │
└──────────────────────────────────────────┘

Daily      sync     collect and tag new links
           review   confirm or change tags
           publish  write confirmed items to your notes
Settings   setup    folder and language

Next  shelf review  3 items are waiting
```

On an empty workspace the box says that nothing is set up, and the next step is `shelf setup`.

## A setup question

```text
[1/2] Folder for published notes
  Now: ~/notes
  Press Enter to keep ~/notes
  ›
```

The end of setup shows every saved value in a box, then the next command.

## A menu

```text
? Tag for “Why terminals count columns” (↑↓ move, Enter select, q back)
❯ Terminals (suggested)
  Fonts
  Type another tag…
```

## One item to review

```text
━━ Item 2 of 12 ━━
From     example.org, 3 May
Title    Why terminals count columns
┌─ Suggested ──────────────────────────────┐
│ Tag      Terminals                       │
│ Because  The text is about cell widths   │
└──────────────────────────────────────────┘
? What next (↑↓ move, Enter select, q back)
❯ Confirm
  Change the tag
  Confirm all 4 items in Terminals
  Read the full text
```

## Long work

```text
━━ 1 Tag ━━
✓ [1/7] Why terminals count…  Terminals
⠹ [2/7] A pipe is not a…  8s
⠹ [3/7] Reading keys one…  6s
```

## A question about cost

```text
12 drafts will be written again, with about 24 model requests. Published notes stay as they are.
? Continue? [y/N]
```

Without a terminal, exit code 1:

```text
✗ 12 drafts would be written again, and there is no terminal to confirm it.
  → shelf rewrite --allow-redraft
```

## An error that continues

```text
✗ Tagging stopped at “A pipe is not a terminal”: the tagger is not signed in.
  Sign in, then run the same command. 4 of 7 items are tagged and will not be sent again.
  → tagger login
  → shelf sync
  Raw reply: ~/.local/share/shelf/errors/tag-5.txt
```

## The end of a command

```text
✓ 9 items published to ~/notes/links.md
! 3 items are waiting: their tags are not confirmed
    2  A pipe is not a terminal
    5  Reading keys one at a time
    9  Colors that survive a log file

Next  shelf review  confirm them, then publish again
```

## Help of one command

```text
shelf rewrite  Write drafts again from the saved items

Usage
  shelf rewrite [-h] [--allow-redraft] [NUMBER ...]

Arguments
  NUMBER           draft numbers from `shelf`; all drafts when left out

Options
  -h, --help       Show this help
  --allow-redraft  replace more than five drafts without asking

Examples
  shelf rewrite 2
  shelf rewrite --allow-redraft
```
