# linkshelf

Keeps a reading list as Markdown files in `shelf/`.

## Labels on new issues

When an issue is opened, the `triage` workflow asks an AI agent for one label and a short reason.
The agent writes `triage/result.json`, and `tools/apply_label.py` adds the label.

## Weekly link report

Every Monday the `link-report` workflow asks an AI agent to group the links in `shelf/` by topic.
Download the `link-report` artifact to read it.
