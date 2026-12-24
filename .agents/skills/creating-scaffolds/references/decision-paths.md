# Writing a decision path

The decision path is the part of a plugin a user reads before trusting it. It answers: given
what my repository has, which architecture should I use, and what do I give up?

It is also what the setup skill runs when a user gives no clue, for example "add AI review". The
question goes in `scaffold.json` and the answers in the adapters:

```json
"questions": {
  "model": {
    "ask": "Which AI account will run the reviews?",
    "decided_by": "the request names a subscription, key or runtime; repository files only order the answers"
  }
}
```

- **`ask`** uses words the user knows (an account, a host), not port or adapter names.
- **`decided_by`** names evidence that settles the port. A choice that costs money or needs a
  secret is settled by the request, not by a file that hints at it.
- **`answer`** in each `adapter.json` is one option of the question.
- **Side by side:** when users may want several options at once, add an adapter for the
  combination (`claude-or-codex`), so a single choice never brings the other option's files.

## Shape

1. One question per port, asked in an order where earlier answers narrow later ones.
2. Each answer leads to an adapter id and its status.
3. A table under the tree gives the reason and the trade-off for every fixed decision the plugin
   makes for the user (not only the ports).

```text
Which AI account will run the reviews?
├─ Claude ──────────────────▶ model=claude (verified)
├─ OpenAI, with Codex ──────▶ model=codex (documented)
├─ both, side by side ──────▶ model=claude-or-codex (documented)
└─ none ────────────────────▶ stop: the workflow needs a model
          ▼
Where do pull requests live?
├─ GitHub ──▶ platform=github-actions (verified)
└─ elsewhere ──▶ platform=local (documented): run it by hand
```

| Decision | Choice | Because | Trade-off |
| --- | --- | --- | --- |
| Who posts comments | a stdlib script, not the model | same output for every model; the model job stays read-only | one more job in the workflow |
| Where the rules live | generated copy in the target repo | CI needs no access to this repository | upgrades need a re-apply |

## Checks before you commit

- Every port has `ask` and `decided_by`, and the tree contains the `ask` sentence unchanged.
- Every selectable adapter has an `answer` and appears in the tree as `port=id`; an `unsupported`
  one has a note on why.
- A behavior scenario marked `"undecided": true` checks that the skill asks and writes nothing.
- `choose_when` in each `adapter.json` says the same thing as its branch in the tree; the setup
  skill reads `choose_when` to recommend.
- No sentence describes how the design changed; state what it is and why.
