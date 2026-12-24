# Product standard

Every plugin is a product. It passes the same gates in the same order, and CI checks each gate
that a machine can check. `python3 ci/validate_plugins.py` is the source of truth; this page
explains the gates.

## Contents

- [Gates](#gates)
- [Branches and releases](#branches-and-releases)
- [README outline](#readme-outline)
- [Adapter status](#adapter-status)

## Gates

```text
① Proposal ──▶ ② RED ──▶ ③ GREEN ──▶ ④ Trial ──▶ ⑤ Review ──▶ ⑥ Release
```

| Gate | The author does | CI checks |
| --- | --- | --- |
| ① Proposal | Name the problem, the ports, at least two options per decision, and why existing tools fall short | README has a Decision path diagram and a support row per adapter; every port has a question and every selectable adapter an answer, and the diagram shows them |
| ② RED | Write 3+ behavior scenarios and the trigger queries; run the baseline arm before any SKILL.md; record the failures | `evals/<skill>/` has both eval files and `baseline.md`; the setup skill has an `"undecided": true` scenario |
| ③ GREEN | Write the smallest skill and core that fix those failures; re-run both arms | The latest `baseline.md` score row shows the skill beating the baseline |
| ④ Trial | Run the scaffold on a real repository and fix false positives | README Evaluation names the trial, or says there has not been one |
| ⑤ Review | Open a pull request into `main`; it gets an AI review and a human review | The validator, unit tests and secret scan pass |
| ⑥ Release | Bump `plugin.json` version (semver) and add the CHANGELOG entry | The CHANGELOG has the current version; changed plugins have a new version |

Structural rules that hold at every gate:

- `core/` and `skills/` never name a model adapter's markers.
- `skills/setting-up-<plugin>/scripts/scaffold.py` is byte-identical to `lib/scaffold.py`.
- Every `uses:` in a generated or repository workflow is a full commit sha with the release as a
  comment (`actions/checkout@<40 hex> # v5.1.0`). A tag can be moved to other code; a sha cannot.
- On a first run, `scaffold.py apply` writes nothing while a port is undecided
  ([architecture.md](architecture.md#deciding-or-asking)).
- Plugin and skill names never contain a model or vendor name.
- README and SKILL.md contain no placeholders and no decision history ([writing.md](writing.md)).

## Branches and releases

- `main` holds the framework and released plugins only.
- Each plugin is built on its own `plugin/<name>` branch and reaches `main` through a reviewed
  pull request.
- A release is a version bump plus a tag `<plugin>-v<version>`.

## README outline

Every plugin README starts with `# <plugin>` and has these sections, in this order:

| Section | Holds | Diagram |
| --- | --- | --- |
| What it does | One sentence, plus Use when and Not for | |
| Architecture | Components and data flow | ```` ```text ```` block required |
| Decision path | The questions the setup skill asks and where each answer leads, plus a table of decision, choice, because, trade-off | ```` ```text ```` block required |
| Support matrix | One row per adapter: port, adapter, status, notes | |
| Install | Marketplace and `install.sh` commands | |
| Usage | Complete commands a reader can paste | |
| Security model | Trust boundaries, untrusted inputs, permissions, where secrets live | |
| Evaluation | Behavior and trigger scores, real-repo trial | |
| Limitations | Known gaps | |

The template in `templates/plugin/README.md` has this outline.

## Adapter status

| Status | Meaning | Generator |
| --- | --- | --- |
| `verified` | Run end to end on a real repository | Used without comment |
| `documented` | Written from the provider's docs, not yet run | Used with a warning in the plan |
| `unsupported` | The gap is known and listed | Refused |
