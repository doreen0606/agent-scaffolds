---
name: creating-scaffolds
description: Designs and builds a plugin in the agent-scaffolds repository, or adds a model or platform adapter to one, using its ports-and-adapters framework, eval-first gates and fixed README outline. Use when asked to create a new scaffold or plugin here, turn a workflow into a scaffold, support another AI model or CI platform in an existing plugin, or change a plugin's architecture. Not for using an installed plugin in another repository, reviewing a pull request, or editing the framework's own ci/ and lib/ code.
---

# Creating scaffolds

A plugin here is a product that recommends an architecture for someone else's repository and
generates it. Design it so a new AI model or CI platform is a new adapter folder, and nothing in
the core changes. `python3 ci/validate_plugins.py` rejects work that skips a step below.

## Workflow

```
- [ ] 1. Branch: plugin/<name> (never work on main)
- [ ] 2. Find the ports
- [ ] 3. Write the decision path
- [ ] 4. RED: evals and baseline before any skill text
- [ ] 5. Core, then adapters, then skills
- [ ] 6. GREEN: re-run both arms, record the score
- [ ] 7. README, CHANGELOG, validator, tests
```

1. **Branch.** `git switch -c plugin/<name>`, then `python3 scripts/new_plugin.py <name>`.
   Adding an adapter to an existing plugin also gets its own branch.
2. **Find the ports.** List every point where the workflow depends on a choice the user's
   repository makes. Each one is a port. Typical ports:
   - `model`: which AI runtime loads the skills and runs the judgement step
   - `platform`: where it runs and publishes (GitHub Actions, GitLab CI, local)
   - domain ports, such as a deploy target or a secret store

   Write each port in `scaffold.json` with one sentence on what it decides. If a step works the
   same for every option, it belongs in the core, not behind a port.
3. **Write the decision path** before any code: a ```` ```text ```` tree of the questions the
   setup skill asks and the adapter each answer selects, and a table of decision, choice,
   because, trade-off. Every decision names at least two options. Put each question in
   `scaffold.json` (`questions.<port>.ask` and `decided_by`) and its options in the adapters
   (`answer`), so a user who only says "set it up" is asked instead of given a default. See
   [references/decision-paths.md](references/decision-paths.md).
4. **RED.** Write 3+ behavior scenarios from real requests, one of them `"undecided": true`, and
   ~20 trigger queries, run
   `python3 ci/run_behavior_evals.py --skill <skill> --arm baseline`, and record what failed in
   `baseline.md`. The skill exists to fix those failures; see `docs/eval-guide.md`.
5. **Build in this order.**
   - **Core:** contracts (schemas) between the judgement step and the deterministic steps, and
     stdlib-only scripts for everything deterministic. No model, tool, action or secret names.
   - **Adapters:** one folder per option with `adapter.json` (`status`, `summary`,
     `choose_when`, `answer`, `markers`, `files`, `links`, `requires`) and its files. New adapters start
     as `documented`; only an end-to-end run makes one `verified`.
   - **Skills:** the setup skill (from the template) and any runtime skill. Runtime skills say
     what to produce, as the core contract, never which tool posts it.
6. **GREEN.** Re-run both arms, fix what still fails, add the score row to `baseline.md`.
7. **Finish.** Fill every README section, add the support-matrix row for every adapter, write
   the CHANGELOG entry, then run the checks:
   ```bash
   python3 ci/validate_plugins.py
   python3 -m unittest discover -s tests
   python3 -m unittest discover -s plugins/<name>/tests
   ```

## Design rules

- **The model judges; code acts.** Parsing, validation, posting, file writes and permission
  checks are scripts with tests. The model's output crosses a schema before code uses it.
- **Least privilege per stage.** The step that runs a model gets read access only; a separate
  deterministic step holds write access.
- **Untrusted input stays data.** Pull request text, issue text and fetched pages never go into
  a prompt or a shell command unquoted; instruction files are read from the trusted branch.
- **Generated, pinned, checkable.** Targets get files plus `.scaffolds/<plugin>.json`; never ask
  a target's CI to fetch this repository at run time.
- **Model names live only in adapters.** That includes tool names, action names, secret names and
  skill-folder paths. The adapter lists them as `markers` so CI can enforce it.
- **Say what was not run.** If an adapter, model or platform has not been exercised, its status is
  `documented` and the README says so.

## Gotchas

- An adapter with no files is still worth listing when it changes nothing but the recommendation;
  a `documented` adapter with a clear `choose_when` beats silence.
- Do not add a port for a choice with one realistic option; add it when a second option appears.
- Never name private or internal sources in this public repository (`docs/writing.md`).
