$ErrorActionPreference = "Stop"

if (-not (Get-Command npx -ErrorAction SilentlyContinue)) {
    throw "Node.js/npm (npx) is required to install Claude Code Templates."
}

$arguments = @(
    "--yes",
    "claude-code-templates@latest",
    "--skill", "security/vulnerability-scanner,development/code-reviewer,creative-design/frontend-design,development/senior-frontend",
    "--agent", "development-tools/code-reviewer,development-team/ui-ux-designer",
    "--command", "testing/generate-tests,utilities/code-review",
    "--hook", "security/secret-scanner",
    "--yes"
)

npx @arguments
if ($LASTEXITCODE -ne 0) {
    throw "Claude Code Templates installation failed with exit code $LASTEXITCODE."
}
