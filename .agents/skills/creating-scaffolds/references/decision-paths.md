# Writing a decision path

The decision path is the part of a plugin a user reads before trusting it. It answers: given
what my repository has, which architecture should I use, and what do I give up?

## Shape

1. One question per port, asked in an order where earlier answers narrow later ones.
2. Each answer leads to an adapter id and its status.
3. A table under the tree gives the reason and the trade-off for every fixed decision the plugin
   makes for the user (not only the ports).

```text
Which AI runtime does the team pay for?
├─ Claude subscription ──▶ model=claude (verified)
├─ OpenAI API key ───────▶ model=codex (documented)
└─ neither ──────────────▶ stop: the workflow needs a model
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

- Every port in `scaffold.json` has a question in the tree.
- Every adapter appears in the tree or in a note on why it is not recommended.
- `choose_when` in each `adapter.json` says the same thing as its branch in the tree; the setup
  skill reads `choose_when` to recommend.
- No sentence describes how the design changed; state what it is and why.
