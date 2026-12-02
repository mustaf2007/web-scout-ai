$ErrorActionPreference = "Stop"

if (-not (Get-Command npx -ErrorAction SilentlyContinue)) {
    throw "Node.js/npm (npx) is required to install Claude Code Templates."
}

# Install only reviewed skills. Hooks, agents, commands and MCP servers are
# intentionally excluded; see .claude/README.md for the rationale.
$arguments = @(
    "--yes",
    "claude-code-templates@latest",
    "--skill", "security/vulnerability-scanner,development/code-reviewer,creative-design/frontend-design",
    "--yes"
)

npx @arguments
if ($LASTEXITCODE -ne 0) {
    throw "Claude Code Templates installation failed with exit code $LASTEXITCODE."
}
