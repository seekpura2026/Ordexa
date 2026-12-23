#!/usr/bin/env bash
# Commit and push the skill repo. Usage: scripts/autosync.sh ["commit message"]
set -euo pipefail
cd "$(dirname "$0")/.."
git add -A
if git diff --cached --quiet; then
  echo "autosync: no changes"
  exit 0
fi
msg="${1:-chore: skill auto-sync $(date -u +%Y-%m-%dT%H:%M:%SZ)}"
git commit -m "$msg"
git push origin HEAD:main
