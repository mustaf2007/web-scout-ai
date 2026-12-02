#!/usr/bin/env bash
set -euo pipefail

if ! command -v npx >/dev/null 2>&1; then
  echo "Node.js/npm (npx) is required to install Claude Code Templates." >&2
  exit 1
fi

# Install only reviewed skills. Hooks, agents, commands and MCP servers are
# intentionally excluded; see .claude/README.md for the rationale.
npx --yes claude-code-templates@latest \
  --skill security/vulnerability-scanner,development/code-reviewer,creative-design/frontend-design \
  --yes
