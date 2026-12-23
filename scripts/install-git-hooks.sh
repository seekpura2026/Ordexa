#!/usr/bin/env bash
# Install a post-commit hook that pushes main to origin. Push failures are logged
# and do not undo the commit; run scripts/autosync.sh to retry explicitly.
set -euo pipefail
cd "$(dirname "$0")/.."
hook=".git/hooks/post-commit"
cat > "$hook" <<'HOOK'
#!/usr/bin/env bash
cd "$(git rev-parse --show-toplevel)"
git push origin HEAD:main >>.git/autosync-push.log 2>&1 || true
HOOK
chmod +x "$hook"
echo "installed $hook"
