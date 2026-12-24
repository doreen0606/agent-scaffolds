#!/usr/bin/env bash
# Link the skills of this repo's plugins into an agent's personal skills folder.
#
#   ./install.sh --target codex                    # every plugin, into ~/.agents/skills
#   ./install.sh --target claude ai-code-review    # one plugin, into ~/.claude/skills
#   ./install.sh --target codex --force            # also replace same-named skills from elsewhere
#
# Claude Code users can install through the marketplace instead (see README.md); this script
# is for Codex and for working on the plugins locally. Skills are symlinked, never copied:
# setup skills find their plugin's adapters through the link, and `git pull` updates them.
# An existing entry is replaced only if it links into this repo, unless --force is given.
set -euo pipefail

TARGET=""
FORCE=0
ONLY=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --target) TARGET="${2:-}"; shift ;;
    --force) FORCE=1 ;;
    -h|--help) sed -n '2,11p' "$0"; exit 0 ;;
    -*) echo "error: unknown option $1" >&2; exit 2 ;;
    *) ONLY+=("$1") ;;
  esac
  shift
done

case "$TARGET" in
  claude) DEST="${CLAUDE_SKILLS_DIR:-$HOME/.claude/skills}" ;;
  codex) DEST="${AGENTS_SKILLS_DIR:-$HOME/.agents/skills}" ;;
  *) echo "error: --target must be claude or codex" >&2; exit 2 ;;
esac

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLUGINS="$REPO_DIR/plugins"
[[ -d "$PLUGINS" ]] || { echo "no plugins/ in $REPO_DIR on this branch; nothing to install"; exit 0; }
mkdir -p "$DEST"

wanted() {
  [[ ${#ONLY[@]} -eq 0 ]] && return 0
  local n; for n in "${ONLY[@]}"; do [[ "$n" == "$1" ]] && return 0; done
  return 1
}

count=0
for plugin in "$PLUGINS"/*/; do
  pname="$(basename "$plugin")"
  wanted "$pname" || continue
  for skill in "$plugin"skills/*/; do
    [[ -f "$skill/SKILL.md" ]] || continue
    name="$(basename "$skill")"
    link="$DEST/$name"
    if [[ -e "$link" || -L "$link" ]]; then
      if [[ -L "$link" && "$(readlink "$link")" == "$PLUGINS/"* ]] || [[ $FORCE -eq 1 ]]; then
        rm -rf "$link"
      else
        echo "skipped $name: $link exists and was not installed from this repo (use --force)"
        continue
      fi
    fi
    ln -s "${skill%/}" "$link"
    echo "linked  $pname/$name -> $link"
    count=$((count + 1))
  done
done

echo
echo "Linked $count skill(s) into $DEST. Restart the agent so it picks them up."
