# legends-github agent recipe

Complete workflow recipe for `legends-github`. See also [docs/GITHUB-RECIPE.md](GITHUB-RECIPE.md).

## CLI Entrypoint and Global Options

Run all workflows through the portable Python entrypoint from the module root:

```bash
python legends_github.py [--offline] [--artifacts-dir PATH] <workflow> [options]
```

| Workflow | Command | Purpose | Mutation Flags |
| --- | --- | --- | --- |
| Capabilities | `python legends_github.py capabilities` | Emit machine-readable JSON workflow contract | Read-only |
| Readiness | `python legends_github.py verify --path /path/to/repo` | Check local readiness, `git`, `gh` version security floor/capabilities, and optional providers | Read-only |
| Audit | `python legends_github.py audit --path /path/to/repo` | Collect repository evidence and prioritize findings | Read-only |
| SEO | `python legends_github.py seo --path /path/to/repo` | Derive keyword hypotheses from repository evidence | Read-only |
| Research | `python legends_github.py research --path /path/to/repo` | Estimate or collect live DataForSEO search evidence | `--execute` |
| Discover | `python legends_github.py discover --path /path/to/repo` | Plan evidence-backed organic discovery experiments | Read-only |
| Metadata | `python legends_github.py meta --path /path/to/repo` | Plan or apply repository description, homepage, and topics | `--apply` |
| README | `python legends_github.py readme --path /path/to/repo` | Preview or write README improvements and local artwork | `--write`, `--generate-assets` |
| Community | `python legends_github.py community --path /path/to/repo` | Plan or write contributor health files | `--write-files` |
| Legal | `python legends_github.py legal --path /path/to/repo` | Inventory licensing and attribution for review | `--write-files` |
| Release | `python legends_github.py release --path /path/to/repo` | Plan changelog and release preparation | `--write-files`, `--create-release`, `--publish` |
| Social Preview | `python legends_github.py social-preview --repo OWNER/REPO --image PATH --output OUT.json` | Prepare or verify (`--verify`) the 1280x640 social preview | `--verify` |
| Portfolio | `python legends_github.py empire --path /path/to/repo` | Plan portfolio presentation across repositories | `--generate-avatar` |
| Star Lists | `python legends_github.py lists --path /path/to/repo --name LIST` | Inspect, create, or synchronize GitHub Star Lists (`UserList`) via GraphQL | `--apply`, `--exact`, `--reorder` |
| Cache Status | `python legends_github.py cache-status --path /path/to/repo` | Inspect saved workflow evidence and cache state | Read-only |
| Setup Check | `python github/scripts/validate_setup.py --mode portable --path /path/to/repo --json` | Validate runtime, `git`, `gh` security floor/capabilities, and cache readiness | Read-only |
| DataForSEO Setup | `python github/scripts/setup_dataforseo.py --check --json` | Check or `--install` pinned `legends-dataforseo` | `--install` |
| Banner Renderer | `python github/scripts/render_banner.py --title SLUG --subtitle-line LINE --font PATH --output-dir DIR` | Render 4096x1024 banner and 1024x256 preview | Fresh dir only |
| Social Renderer | `python github/scripts/render_social_preview.py --title SLUG --subtitle TEXT --font PATH --output PATH.png [--force]` | Render 1280x640 Open Graph card | `--force` |

## Standard Execution Sequence

1. **Verify readiness**:

   ```bash
   python legends_github.py verify --path /path/to/repo
   ```

2. **Collect repository evidence**:

   ```bash
   python legends_github.py audit --path /path/to/repo
   ```

3. **Run targeted workflows (preview first)**:

   ```bash
   python legends_github.py readme --path /path/to/repo
   python legends_github.py meta --path /path/to/repo
   python legends_github.py community --path /path/to/repo
   python legends_github.py legal --path /path/to/repo
   python legends_github.py release --path /path/to/repo
   ```

4. **Prepare and verify social preview**:

   ```bash
   python github/scripts/render_social_preview.py --title repo-slug --subtitle "approved copy" --font "/path/to/Legends-Regular.ttf" --output assets/social-preview.png
   python legends_github.py social-preview --repo OWNER/REPO --image assets/social-preview.png --verify --output /outside/repo/verified.json
   ```

## Official GitHub Surfaces

`legends-github` runs directly on Python 3.11+ and the official GitHub CLI (`gh`). Check `python legends_github.py verify --path /path/to/repo` before relying on newer `gh` flags: `verify` reports `gh_version`, `gh_version_meets_security_floor`, `gh_security_advisory`, and structured capability flags (`event_listen`, `pr_checkout_worktree`, `comment_attach`, `logout_revokes_oauth`, `sha256_repo`, `pr_review_attach`, `expiring_auth_default`, `pr_comment_event_stream`).

### GitHub CLI (`gh v2.108.0+`)

- **Recommended security floor (`>= 2.108.0`):** `validate_setup.py` and `verify` warn whenever installed `gh` is below `2.108.0`. `cli/cli` through `v2.108.0` patches 9 security advisories (`GHSA-45h6-2fh4-pr93`, `GHSA-4946-22jg-pg7m`, `GHSA-5v78-vjjq-j2fj`, `GHSA-3j6c-526c-w465`, `GHSA-q2rq-2r2v-2jm5`, `GHSA-mjfw-qpmw-c8p9`, `GHSA-mrhx-xw2w-4289`, `GHSA-jxhj-jfw3-9f2v`, `GHSA-pm92-hqc9-6v6p`), covering C1/terminal escape neutralization across `gh api`, `gh repo read-file`, verbose HTTP logging, `gh codespace ports`, `gh agent-task view --log`, and `gh skill`, `gh skill update` repo-confusion and `gh codespace jupyter` localhost protections, plus `v2.108.0` fixes for leading-`-` argument injection in `gh codespace cp` (`GHSA-jxhj-jfw3-9f2v`) and extension manifest replacement in `gh extension upgrade` (`GHSA-pm92-hqc9-6v6p`). Offline and local read-only verification still completes honestly with a warning when an older `gh` is installed.
- **Expiring auth tokens by default (`gh auth login`; `capabilities.expiring_auth_default`, `gh >= 2.108.0`):** Interactive browser and device logins via `gh auth login` now issue short-lived expiring OAuth tokens (a few hours) that `gh` refreshes automatically on subsequent CLI calls. `gh` warns on `stderr` when credential storage or token refresh fails (`v2.106.1+`), and interrupting a `gh` process mid-refresh can leave auth state broken. For headless or scheduled automation, prefer `GH_TOKEN`, `GITHUB_TOKEN`, or `gh auth login --with-token` (all unaffected), or opt out explicitly with `--no-expiring` or `expiring_credentials: disabled`, and avoid aggressive short timeouts or `SIGKILL` during `gh` invocations.
- **Event streaming (`gh event listen`, `gh event subscription`; `capabilities.event_listen`, `gh >= 2.98.0`; `capabilities.pr_comment_event_stream`, `gh >= 2.108.0`):** Subscribe to and stream PR/repository events over SSE instead of tight API polling loops; `gh >= 2.108.0` adds `com.github.pull_request.comment.created.v1` (with `data.api_url` pointing to the new comment). **Idempotency note:** GitHub Event Streams may deliver the same event more than once; consumers and automation hooks must deduplicate or handle repeated deliveries idempotently.
- **SHA-256 Git repositories (`gh repo create --hash-algorithm sha256`, `gh extension create --hash-algorithm sha256`, `gh pr create --fill`; `capabilities.sha256_repo`, `gh >= 2.107.0`):** Supports SHA-256 Git object format creation, preserves local object format with `--source`, and accepts 64-character SHA-256 commit IDs in `gh pr create --fill`.
- **Isolated PR worktrees (`gh pr checkout --worktree`; `capabilities.pr_checkout_worktree`, `gh >= 2.100.0`):** Check out a pull request into a dedicated git worktree without disturbing uncommitted work in the main checkout.
- **Comment and PR review attachments (`gh pr comment --attach`, `gh issue comment --attach`, `capabilities.comment_attach`, `gh >= 2.100.0`; `gh pr review --attach`, `capabilities.pr_review_attach`, `gh >= 2.107.0`):** Attach screenshots, images, videos, logs, or verification artifacts directly when posting PR/issue comments or submitting PR reviews (repeatable `--attach`).
- **Issue artifacts (`gh issue artifact`):** Inspect and work with issue-attached artifacts directly from the CLI.
- **Changed default on logout (`gh auth logout`; `capabilities.logout_revokes_oauth`, `gh >= 2.106.0`):** `gh auth logout` now revokes the selected account's GitHub CLI OAuth token remotely by default and clears saved HTTPS Git helper credentials before removing local auth config. Pass `--no-revoke` explicitly if you only want legacy local-only removal.
- **Large Actions log lines (`gh run view`, `gh >= 2.106.0`):** Fixes truncation and loss on workflow log lines exceeding 64 KiB.
- **Removed command (`gh repo garden`, removed in `gh 2.101.0`):** Do not invoke or suggest `gh repo garden` in scripts or recipes.

### Adjacent Official Upstream MCP Surface (`github/github-mcp-server v2.4.1`)

`github/github-mcp-server` (`v2.4.1`) is GitHub's official upstream MCP server. It is **not required by `legends-github`** and **ambient MCP remains off** for all `legends-github` workflows (which remain pure Python + `gh` CLI with zero ambient MCP tool bloat). Documented here strictly as an optional adjacent upstream surface when an operator explicitly enables it outside `legends-github`:

- **Code quality, auto-merge, and Copilot task tools (`v2.4.x`):** Adds `list_code_quality_findings`, pull request auto-merge, automation group and Copilot task status tools, issue planning statuses including `Draft`, PR Artifacts API updates, pre-execution repository identifier validation, and Antigravity CLI MCP setup documentation.
- **Security alert update tools:** Native tools for updating Dependabot alerts, code-scanning alerts, and secret-scanning alerts.
- **MCP Skills (`v2.2.0+`):** Server-advertised workflow skill bundles for MCP-native hosts.
- **Code Mode typed schemas (`v2.0.0+`):** Structured, typed output schemas for Code Mode tool execution.

## EDR and Security Guardrails

- Zero browser state or local desktop credential store reads (Chromium/Firefox cookie, session, or local storage databases, DPAPI, Keychain).
- Zero executable shell wrappers (`.ps1`, `.sh`, `.bat`, `.cmd`, `.vbs`, `.wsf`, `.hta`, `.scr`) shipped inside the repository.
- Outbound network traffic is restricted to explicit user-invoked GitHub CLI (`gh`) commands, HTTPS GitHub social-preview image verification, and optional DataForSEO API requests (`--execute`).
- All PNG and WebP assets are stripped of ancillary metadata chunks (`tEXt`, `iTXt`, `zTXt`, `eXIf`, `EXIF`, `XMP`) before commit.
- Read before writing; keep remote changes opt-in (`--apply`, `--create-release`, `--publish`, `--execute`).
- Never fabricate metrics, license provenance, or search volume, and never claim a social preview is live until `--verify` passes.
