# Claude Code toolkit for WebScout AI

This repository uses the open-source [Claude Code Templates](https://www.aitmpl.com/) catalog as an optional development-assistance toolkit. Components are installed into the local checkout; they are not runtime dependencies of WebScout and do not affect the deployed Streamlit app.

## Curated components

| Component | Type | Project use |
|---|---|---|
| `security/vulnerability-scanner` | Skill | Review SSRF, URL validation, parser boundaries, file handling and agent/data-flow risks |
| `development/code-reviewer` | Skill | Review diffs for correctness, regressions, maintainability and security |
| `creative-design/frontend-design` | Skill | Improve the Streamlit visual system without generic redesigns |
| `development/senior-frontend` | Skill | Review UI implementation quality and accessibility |
| `development-tools/code-reviewer` | Agent | Independent second-pass review |
| `development-team/ui-ux-designer` | Agent | Usability and interaction review for Streamlit workspaces |
| `testing/generate-tests` | Command | Generate targeted regression tests from changed modules |
| `utilities/code-review` | Command | Run a structured review workflow |
| `security/secret-scanner` | Hook | Detect likely credentials before they are committed |

## Install

Run the installer from the repository root:

- Windows: `powershell -ExecutionPolicy Bypass -File scripts/install_claude_toolkit.ps1`
- macOS/Linux: `bash scripts/install_claude_toolkit.sh`

The installer uses the official CLI and the component identifiers above. Review component previews/source on aitmpl.com before installing or updating them. The CLI downloads files and runs its installation logic; use it only in a trusted development environment.

## Operating rules

- Toolkit components are advisory development tools, not security certification.
- Review generated code and hook behavior before accepting changes.
- The secret-scanner hook is a local developer safeguard; retain GitHub secret scanning and normal credential hygiene as separate controls.
- Do not install unrelated MCP integrations or grant new external service permissions without a clear project need.
- No component can resolve the deployment-level DNS rebinding/SSRF issue by itself. Production arbitrary-URL collection still requires connection-time network egress controls.
- The toolkit is optional. WebScout runtime and tests must not depend on Claude Code or Node.js.
