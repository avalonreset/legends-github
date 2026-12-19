#!/usr/bin/env python3
"""Validate that legends-github is ready for CLI, API, or both."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from cache_state import append_run_cache, probe_repo_cache, write_setup_cache
from github_runtime import (
    GH_CAPABILITY_MIN_VERSIONS,
    GH_SECURITY_ADVISORIES_FIXED_IN_FLOOR,
    MIN_RECOMMENDED_GH_VERSION,
    MIN_RECOMMENDED_GH_VERSION_STR,
    dataforseo_available,
    gh_auth_ok,
    gh_capabilities_for_version,
    gh_cli_version,
    gh_security_advisory_for_version,
    gh_version_at_least,
    have_command,
    offline_mode,
    parse_gh_version,
    pillow_available,
    repo_slug_from_git,
    resolve_repo_root,
)
from runtime_paths import runtime_paths_payload


def _check(label: str, passed: bool, detail: str = "") -> dict:
    return {"label": label, "passed": bool(passed), "detail": detail}


def validate_setup(repo_root: Path, mode: str = "portable", allow_missing_gh_auth: bool = False) -> dict:
    """Validate legends-github runtime readiness."""
    checks = []
    repo_slug = repo_slug_from_git(repo_root) or ""
    cache_dir, cache_writable = probe_repo_cache(repo_root)

    dataforseo_helper = SCRIPT_DIR / "setup_dataforseo.py"
    headless_runner = SCRIPT_DIR / "run_headless.py"
    pillow_ready = pillow_available()
    dataforseo_ready = dataforseo_available()
    gh_installed = have_command("gh")
    gh_version_info = gh_cli_version() if gh_installed else None
    gh_version_str = gh_version_info["version"] if gh_version_info else None
    gh_meets_floor = gh_version_at_least(gh_version_info, MIN_RECOMMENDED_GH_VERSION)
    gh_caps = gh_capabilities_for_version(gh_version_info)
    gh_advisory = gh_security_advisory_for_version(gh_version_info, installed=gh_installed)

    checks.append(_check("Python runtime available", sys.version_info >= (3, 11), sys.version.split()[0]))
    checks.append(_check("Git installed", have_command("git"), shutil.which("git") or "not found"))
    checks.append(_check("GitHub CLI installed", gh_installed, shutil.which("gh") or "not found"))
    if gh_installed:
        if gh_version_str:
            floor_detail = (
                f"gh {gh_version_str} >= {MIN_RECOMMENDED_GH_VERSION_STR}"
                if gh_meets_floor
                else (
                    f"gh {gh_version_str} < {MIN_RECOMMENDED_GH_VERSION_STR} "
                    f"(upgrade recommended; fixes {len(GH_SECURITY_ADVISORIES_FIXED_IN_FLOOR)} advisories)"
                )
            )
        else:
            floor_detail = f"gh version unparseable (recommended >= {MIN_RECOMMENDED_GH_VERSION_STR})"
        checks.append(_check("GitHub CLI version meets security floor", gh_meets_floor, floor_detail))
    checks.append(_check("Node.js installed", have_command("node"), shutil.which("node") or "not found"))
    checks.append(_check("npx available", have_command("npx"), shutil.which("npx") or "not found"))
    checks.append(_check("Repo cache directory writable", cache_writable, str(cache_dir)))
    checks.append(_check("Repo has a git remote", bool(repo_slug), repo_slug or "origin not resolved"))

    auth_ok = gh_auth_ok()
    if not offline_mode():
        if allow_missing_gh_auth:
            checks.append(_check("GitHub CLI authenticated", auth_ok, "optional; --allow-missing-gh-auth supplied"))
        else:
            checks.append(_check("GitHub CLI authenticated", auth_ok, "gh auth status"))

    checks.append(_check("Pillow available", pillow_ready, "PIL import" if pillow_ready else "not found"))
    checks.append(_check("DataForSEO package available", dataforseo_ready, "legends_dataforseo import" if dataforseo_ready else "not found"))
    checks.append(_check("DataForSEO setup helper present", dataforseo_helper.exists(), str(dataforseo_helper)))
    checks.append(_check("Headless runner present", headless_runner.exists(), str(headless_runner)))

    required_labels = {
        "Python runtime available",
        "Git installed",
        "Repo cache directory writable",
        "Headless runner present",
    }
    ready = all(check["passed"] for check in checks if check["label"] in required_labels)
    warnings: list[str] = []
    if not repo_slug:
        warnings.append("No git remote detected. Deterministic runs will use local-only metadata.")
    if not auth_ok and not allow_missing_gh_auth and not offline_mode():
        if gh_caps.get("expiring_auth_default"):
            warnings.append(
                "GitHub CLI is not authenticated (or an expiring gh v2.108.0+ OAuth token expired or failed to refresh). "
                "Live GitHub metadata enrichment is unavailable; re-run `gh auth login`, or use `GH_TOKEN` / `--no-expiring` for headless automation."
            )
        else:
            warnings.append("GitHub CLI is not authenticated. Live GitHub metadata enrichment is unavailable.")
    if not gh_installed:
        warnings.append("GitHub CLI is not installed. Deterministic runs can still execute locally without GitHub enrichment.")
    elif gh_advisory is not None:
        warnings.append(gh_advisory["message"])
    if not pillow_ready:
        warnings.append("Pillow is not installed. Deterministic banner conversion and social preview generation are unavailable.")
    payload = {
        "mode": mode,
        "offline": offline_mode(),
        "readiness_contract": "portable-v1",
        "ready": ready,
        "repo_root": str(repo_root),
        "repo_slug": repo_slug,
        "gh_version": gh_version_str,
        "gh_min_recommended_version": MIN_RECOMMENDED_GH_VERSION_STR,
        "gh_version_meets_security_floor": gh_meets_floor,
        "gh_security_advisory": gh_advisory,
        "checks": checks,
        "capabilities": {
            "image_pipeline_ready": pillow_ready,
            "github_cli_ready": gh_installed,
            "github_metadata_ready": auth_ok and bool(repo_slug),
            "local_headless_ready": ready,
            "dataforseo_runtime_ready": dataforseo_ready,
            "dataforseo_setup_ready": dataforseo_helper.exists(),
            **gh_caps,
        },
        "warnings": warnings,
        "runtime_paths": runtime_paths_payload(repo_root),
    }
    write_setup_cache(
        validation_passed=ready,
        repo_root=str(repo_root),
        repo_slug=repo_slug,
        gh_authenticated=auth_ok,
        gh_version=gh_version_str,
        gh_version_meets_security_floor=gh_meets_floor,
        checked_by=f"validate_setup.py --mode {mode}",
    )
    append_run_cache(
        operation="setup-validate",
        summary=f"Validated legends-github setup for {mode}",
        metadata={"passed": ready, "checks": len(checks), "repo_root": str(repo_root)},
    )
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate legends-github for CLI or API execution")
    parser.add_argument("--mode", default="portable", choices=["portable", "cli", "api", "both"])
    parser.add_argument("--path", default=".", help="Repo root or a path inside the repo")
    parser.add_argument("--allow-missing-gh-auth", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    repo_root = resolve_repo_root(args.path)
    payload = validate_setup(repo_root, mode=args.mode, allow_missing_gh_auth=args.allow_missing_gh_auth)
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print("legends-github Setup Validation")
        print("=" * 40)
        for check in payload["checks"]:
            status = "PASS" if check["passed"] else "FAIL"
            detail = f" -- {check['detail']}" if check["detail"] else ""
            print(f"[{status}] {check['label']}{detail}")
        for warning in payload["warnings"]:
            print(f"[WARN] {warning}")
        print("=" * 40)
        print(f"Ready: {'YES' if payload['ready'] else 'NO'}")
    return 0 if payload["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
