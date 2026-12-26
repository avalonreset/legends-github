# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/),
and this project adheres to [Semantic Versioning](https://semver.org/).

## [0.3.1] - 2026-12-19

- Raised `MIN_RECOMMENDED_GH_VERSION` from `(2, 106, 0)` to `(2, 108, 0)` in `github/scripts/github_runtime.py` and `github/scripts/validate_setup.py`, adding `cli/cli v2.108.0` security advisories `GHSA-jxhj-jfw3-9f2v` (`gh codespace cp` leading-dash argument injection) and `GHSA-pm92-hqc9-6v6p` (`gh extension upgrade` manifest replacement) for 9 advisories covered by the floor.
- Added version-gated `gh` CLI capability flags in `GH_CAPABILITY_MIN_VERSIONS` (`sha256_repo` and `pr_review_attach` for `gh >= 2.107.0`; `expiring_auth_default` and `pr_comment_event_stream` for `gh >= 2.108.0`) and surfaced actionable expiring-token recovery guidance when online `verify` sees unauthenticated `gh >= 2.108.0`.
- Documented `gh v2.107.0`-`v2.108.0` workflows and behavioral changes (`gh auth login` expiring OAuth tokens by default with auto-refresh and `--no-expiring` / `expiring_credentials: disabled` / `GH_TOKEN` guidance, SHA-256 Git repo flags and 64-char SHA-256 commit IDs, `gh pr review --attach`, `com.github.pull_request.comment.created.v1` event stream) alongside optional adjacent `github/github-mcp-server v2.4.1` capabilities in `docs/AGENT-RECIPE.md`, `docs/GITHUB-RECIPE.md`, and `github/references/portable-workflows.md`.
- Re-pinned `requirements-dataforseo.txt` to `legends-dataforseo` `v0.2.0` (`05ae07590b40a9196eb5002884ba833a1a12b044`) with verified SHA-256 checksum, and synced `.legends-router-pin` to canonical `cto-legends` router commit `2fdbdae15a9b6acd001546a7029d54de137f139f`.
- Fixed `legends_github.py --artifacts-dir` so repo-independent invocations (`social-preview` and `--help`) succeed from non-git directories while still enforcing `safe_local_path()` validation and `LEGENDS_GITHUB_HOME` isolation.

## [0.3.0] - 2026-12-03

- Added cross-platform `gh --version` semver parsing (including dev, pre-release, and build metadata suffixes) in `github/scripts/github_runtime.py` and `github/scripts/validate_setup.py` / `verify`, enforcing a `MIN_RECOMMENDED_GH_VERSION = (2, 106, 0)` security floor covering 7 `cli/cli v2.106.0` advisories (`GHSA-45h6-2fh4-pr93`, `GHSA-4946-22jg-pg7m`, `GHSA-5v78-vjjq-j2fj`, `GHSA-3j6c-526c-w465`, `GHSA-q2rq-2r2v-2jm5`, `GHSA-mjfw-qpmw-c8p9`, `GHSA-mrhx-xw2w-4289`).
- Emitted structured `gh_version`, `gh_min_recommended_version`, `gh_version_meets_security_floor`, `gh_security_advisory`, and version-gated `capabilities` (`event_listen`, `pr_checkout_worktree`, `comment_attach`, `logout_revokes_oauth`) while keeping offline/read-only verification non-fatal with explicit upgrade advisories.
- Documented official GitHub CLI (`gh v2.106.0+`) workflows and changed defaults (`gh event listen` / `gh event subscription` idempotency, `gh pr checkout --worktree`, `gh pr/issue comment --attach`, `gh issue artifact`, `gh auth logout` OAuth revocation with `--no-revoke`, `gh run view` >64 KiB log fix, `gh repo garden` removal) alongside `github/github-mcp-server v2.3.0` as an optional adjacent upstream MCP surface in `docs/AGENT-RECIPE.md`, `docs/GITHUB-RECIPE.md`, and `github/references/portable-workflows.md`.
- Synced `.legends-router-pin` and vendored `skills/cto-legends/SKILL.md` to canonical router commit `ff90a8bd234866f4dadd93405d58e67fa3ab82d7`, added `* text=auto eol=lf` to `.gitattributes`, and added hermetic unit tests for `gh --version` parsing and capability flags.
- Integrated and hardened the `lists` workflow (`github/scripts/lists_repo.py`) for GitHub Star Lists (`UserList`) GraphQL inspection, planning, and opt-in synchronization (`--apply`, `--exact`, `--reorder`) with `safe_local_path()` validation, bounded catalog reads, strict username validation, and redacted GraphQL errors.
- Hardened `--artifacts-dir` through `safe_local_path()`, unified `--offline` exit code `2` enforcement to include `--execute`, aligned `capabilities.dataforseo_runtime_ready` with Python `legends_dataforseo` availability, capped `empire` topic sync commands at GitHub's 20-topic API limit, fixed `release` commit diffs to range from the latest existing Git tag (`latest_tag..HEAD`), and updated release row normalization to query `isLatest` so only the latest release is labeled `Latest`.

## [0.2.6] - 2026-11-22

- Sync vendored `cto-legends` router skill pin (`69ddc4f68faa`), enforce LF line endings via `.gitattributes`, and standardize release artifact checksums.

## [0.2.5] - 2026-11-21

- Added the `r1` outlined Legends Font SVG design card suite (`assets/cards/r1/*.svg`) and `scripts/render_cards.py` generator with strict geometric collision assertions and 192 DPI preview rendering.
- Refreshed `README.md` with evergreen documentation for the 13 repository workflows, four-state clean-tree external evidence audits, DataForSEO 20-topic commercial intent synthesis, non-destructive README preservation mode, and 1280x640 Open Graph GraphQL pixel-parity verification.
- Re-pinned `requirements-dataforseo.txt` to `legends-dataforseo` `v0.1.13` (`8c1b7fd7637e834e70bea71c57b6d4581cbc1816`) with SHA-256 verification and removed the hardcoded version string check from `scripts/check_release.py` to keep `README.md` evergreen.

## [0.2.4] - 2026-11-11

- Enforced strict `OWNER/REPO`, GitHub username, git tag/ref, and discussion category slug validation across `github_runtime.py`, `audit_evidence.py`, `meta_repo.py`, `empire_repo.py`, `release_repo.py`, `community_repo.py`, `legal_repo.py`, `seo_repo.py`, and `social_preview.py`, and added `--` / `--end-of-options` argument terminators before positional `gh` and `git` arguments.
- Switched `create_github_release()` and `update_github_release()` in `release_repo.py` from inline `--notes` to UTF-8 `--notes-file` temp files and redacted raw CLI `stderr` from returned error strings.
- Added ancestor-chain symlink/reparse-point refusal (`_safe_path` / `safe_local_path`), defaulted `repo_cache_dir()` to an external directory under `~/.legends-github/repos/<hash>`, enforced exclusive file creation (`--force` to overwrite) in `render_social_preview.py`, and bounded TypeScript file discovery in `community_repo.py`.
- Hardened `fetch_contributor_covenant()` and `fetch_remote_license_template()` with `_NoRedirect`, `ProxyHandler({})`, and 256 KB read bounds; removed legacy `.codex` path helpers and unused `load_env_file()`; re-pinned `requirements-dataforseo.txt` with `#sha256=`; and upgraded `scripts/check_release.py` to full Gold-Standard parity.

## [0.2.3] - 2026-11-05

- Removed legacy `scripts/invite-members.ps1`, `scripts/invite-members.sh`, and orphan `assets/ben.webp` to enforce zero shipped executable shell scripts and clean asset provenance.
- Added metadata-stripped `assets/preview.png` (`1024x256`), `assets/manifest.json`, `THIRD_PARTY_NOTICES.md`, `docs/AGENT-RECIPE.md`, and `scripts/check_release.py` Gold Standard static release gate.
- Documented explicit EDR and Security Guardrails in `AGENTS.md`, `docs/AGENT-RECIPE.md`, and `docs/GITHUB-RECIPE.md`, and normalized punctuation in `github/references/social-preview-sop.md`.

## [0.2.2] - 2026-11-04

- Align `<GITHUB_HOME>` runner path examples in `docs/GITHUB-RECIPE.md` and `github/references/portable-workflows.md` to `<GITHUB_HOME>/github/scripts/run_headless.py` and add source-checkout compatibility wrappers at `scripts/run_headless.py` and `scripts/render_banner.py` alongside `scripts/render_social_preview.py` so agents never encounter `FileNotFoundError` or improvise shell discovery.

## [0.2.1] - 2026-10-29

- Raise minimum supported Python runtime to Python 3.11 (`sys.version_info >= (3, 11)` in `github/scripts/validate_setup.py`, remove Python <3.11 `tomli` dependency from `github/requirements.txt`, and update CI matrix to Python 3.11 and 3.12).
- Re-pin `requirements-dataforseo.txt` to `legends-dataforseo` `v0.1.6` (`58c3409253beaa5614f3f9af0a5b71903d322b55`).
- Harden GitHub Actions workflows with 40-character commit SHA action pins, explicit `contents: read` permissions, and `pip>=26.2.2` before package installation.

## [0.2.0] - 2026-10-22

- Prevented vendored `skills/cto-legends/SKILL.md` router pins from misclassifying non-skill `cto-legends` modules as `Skill/Plugin`, and automatically strip stale `skill`, `plugin`, and build-tool filler topics (`vite`, `webpack`, `prospecting`) on non-skill repositories.
- Broadened README and metadata rubrics (`audit_repo.py`, `audit_evidence.py`, `readme_repo.py`, `meta_repo.py`) to recognize agent-first `cto-legends` onboarding sections, `cto-legends.com` ecosystem homepages, and 8-20 GitHub topic slots.
- Upgraded `seo` and `meta` to recompute up to 20 high-discovery repository topics, descriptions, FAQ prompts, and SERP rank observations directly from imported DataForSEO keyword and SERP exports (`cpc`, `competition_level`, volume-weighted sorting).
- Raised `research` batch limits to up to 100 keywords and 10 SERP queries per run, re-pinned `requirements-dataforseo.txt` to `legends-dataforseo` v0.1.5 (`1e602c00f6cd654329d696e2731548948776479b`), and standardized lowercase hyphenated branding (`cto-legends`, `legends-github`, `legends-geogrid`, `legends-dataforseo`).

## [0.1.2] - 2026-10-10

- Added portable social-preview preparation and live served-image verification,
  with explicit repository/image receipts and truthful incomplete statuses.
- Made supported agent upload, DOM-bound retry after label mismatch, and saved
  image verification part of the repository presentation/release workflow.
- Added macOS to the Python CI matrix and made launcher version reporting follow
  the authoritative VERSION file.

## [0.1.1] - 2026-09-25

- Re-pinned the DataForSEO provider to the router-native kit 0.1.2
  commit. The 0.1.0 pin still pointed at a pre-reset kit commit.

## [0.1.0] - 2026-09-25

- Router-native reset generation: de-skillified to the single `cto-legends` router skill (vendored pinned copy at `skills/cto-legends/SKILL.md`, router commit `6975dcb`).
- Module recipe moved to `docs/GITHUB-RECIPE.md` with no skill frontmatter. Per-module skill dirs, reviewer definitions, host installers, Gemini manifest and shim removed.
- Version file `VERSION` is authoritative. Dependency pin on `legends-dataforseo-kit` re-verified live at the immutable commit.

## [1.5.0] - 2026-09-23

- Full optimization recipe requires live research, applied changes, and evidence receipts.
- DataForSEO Kit v0.4.0 pinned to immutable public source.
- Explicit no-cost-ceiling research mode preserves finite batches, costs, and failure receipts.
- Offline estimates and existing authorized cost ceilings remain supported.

## [1.4.0] - 2026-09-20

### Added

- Fixed-size social-preview renderer and agent-first upload protocol, included in source and installed skill packages.
- Banner-only title, release/checks/license badge formula, and verified six-project artwork.
- Release acceptance fixes for CI script recognition, provenance wording, changelog headings, and unavailable remote metadata.

- Agent-neutral command launcher, capability discovery, offline execution, and per-target artifact isolation.
- Versioned evidence findings, repository profiles, coverage, and practical priorities alongside the legacy score.
- Organic discovery plans with sourced local evidence, comparison briefs, experiments, and measurement templates.
- Regression coverage and Windows/Linux Python CI; read-only GeoGrid validation example.

- Gemini CLI extension manifest and `GEMINI.md` context file so the skill suite can install through `gemini extensions install`.
- `legends-github` social preview image.

### Changed

- Removed the paid image-provider runtime and credential setup. Artwork is optional and prepared from supplied local files.
- Reworked skills and specialist reviewers around portable execution, evidence, and user outcomes.
- Simplified the README, removed mascot artwork, and replaced unsupported SEO claims.
- Fixed audit cache side effects, atomic JSON writes, and metadata topic preservation.

- Renamed public project branding from provider-specific GitHub variants to `legends-github`.
- Updated README, citation metadata, support links, installer splash text, and generated artwork for the `legends-github` name.

## [1.3.0] - 2026-05-09

### Added

- Codex compatibility layer with `install-codex.sh` and `install-codex.ps1`.
- Deterministic headless runtime under `github/scripts/run_headless.py` for audit, SEO, legal, community, metadata, README, release, and empire workflows.
- Python runtime requirements under `github/requirements.txt`.
- Dual-runtime audit orchestration guidance: Claude Code subagents and Codex multi-agents use the same 6 scoring roles.

### Changed

- Claude installers now also copy the headless runtime into `~/.claude/skills/github/scripts/`.
- Image generation standard moved to GPT Image 2 via KIE.ai.
- Skill docs now use Codex-native command names where appropriate while preserving Claude slash-command compatibility.
- Simplified provider-specific marketing copy so the public package presented as a Claude Code product while keeping Codex compatibility documented separately.
- Replaced the square mascot with a GPT Image 2 full-wolf variation.
- Expanded the install experience image to the full README content width.
- Replaced the terminal-style install screenshot with branded low-poly wolf system artwork.

## [1.2.0] - 2026-03-16

### Added

- Standard Operating Procedure (SOP) across all skills: audit generates a numbered remediation plan, each skill hands off to the next logical step, re-audit closes the loop
- Two-phase workflow: Phase 1 (per-repo optimization) and Phase 2 (portfolio optimization via /github empire)
- Canonical skill order: legal -> community -> release -> seo -> meta -> readme
- Clickable image link rules: all generated images output both local file:// and raw GitHub URLs for immediate terminal access
- Social preview generation guidance with download + upload links in github-meta skill
- .github/CODEOWNERS for automated PR review assignment

### Changed

- License changed from proprietary to MIT for open source release
- Repository published publicly under the original provider-specific repo name
- All internal URLs and badge references updated to public repository
- CONTRIBUTING.md rewritten with open source contribution guidelines
- CITATION.cff updated with MIT license and public repository URLs
- GitHub Discussions enabled for community Q&A
- Avatar pipeline simplified to JPEG-only (GitHub rejects WebP, PNGs often exceed 1MB)
- Lossless PNG originals preserved in assets/originals/ for user reference
- Contact email updated to project maintainer address
- All em dashes removed from skill suite (replaced with regular hyphens)

### Removed

- Proprietary license restrictions (membership requirement, redistribution ban)
- Private project language from community files

### Fixed

- Social preview format policy enforced: JPEG only, under 1MB for GitHub upload
- WebP input handling for banner recomposition via KIE.ai

## [1.1.0] - 2026-03-13

### Added

- Empire skill redesign: empire builder mode with profile completeness checks and AI avatar generation
- WebP image pipeline with metadata stripping across all conversion scripts
- Getting Started guide, install screenshot, FAQ, and Best Practices sections in README
- Restart guide and project-folder reminder in installers
- Mascot and BEN branding images
- Skill Forge attribution in README

### Changed

- All images converted from PNG/JPG to WebP for smaller file sizes
- Installer splash screen updated to v1.1 with stronger service messaging
- README optimized for secondary keyword opportunities
- Banner generation reference updated for WebP delivery

### Fixed

- DataForSEO cost gate and competitor search field name
- Avatar detection method for image format rubric
- Markdownlint CI failures with config and rule adjustments
- Empty badge link in README

## [1.0.0] - 2026-03-13

### Added

- Orchestrator skill (`/github`) with intent detection, repo type classification, and DataForSEO integration
- 8 sub-skills: audit, legal, community, release, seo, meta, readme, empire
- 6 parallel scoring agents for repository health audit (0-100 scoring across README, metadata, legal, community, releases, SEO)
- 9 reference guides (banner generation, community files, community templates, license guide, readme framework, releases guide, repo type templates, SEO guide, shared data cache)
- DataForSEO MCP server integration for live keyword research, SERP analysis, and AI visibility tracking
- KIE.ai banner generation with one-shot GPT Image 2 image generation
- Cross-platform installers (Bash for macOS/Linux, PowerShell for Windows)
- Shared data cache system (`.github-audit/` directory) for inter-skill communication
- Portfolio audit mode (`/github audit username`) with parallel multi-repo analysis
- GARE pattern (Gather, Analyze, Recommend, Execute) across all skills with confirmation gates
- SEO-optimized README with professional banner, keyword-integrated headings, and FAQ
- Proprietary license for community distribution
- SECURITY.md with credential handling scope and vulnerability reporting policy
- Full community health suite: CONTRIBUTING.md, CODE_OF_CONDUCT.md, SUPPORT.md, CODEOWNERS, issue templates (YAML forms), PR template, devcontainer, dependabot
- Member invitation scripts for GitHub organization management

[1.4.0]: https://github.com/avalonreset/legends-github/compare/v1.3.0...v1.4.0
[1.3.0]: https://github.com/avalonreset/legends-github/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/avalonreset/legends-github/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/avalonreset/legends-github/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/avalonreset/legends-github/releases/tag/v1.0.0
