#!/usr/bin/env bash
set -euo pipefail

if ! command -v npx >/dev/null 2>&1; then
  echo "Node.js/npm (npx) is required to install Claude Code Templates." >&2
  exit 1
fi

npx --yes claude-code-templates@latest \
  --skill security/vulnerability-scanner,development/code-reviewer,creative-design/frontend-design,development/senior-frontend \
  --agent development-tools/code-reviewer,development-team/ui-ux-designer \
  --command testing/generate-tests,utilities/code-review \
  --hook security/secret-scanner \
  --yes
