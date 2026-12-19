"""Hermetic tests for gh CLI semver parsing, security floor, and capability flags."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "github" / "scripts"))

import github_runtime
import validate_setup


EXPECTED_ADVISORIES = (
    "GHSA-45h6-2fh4-pr93",
    "GHSA-4946-22jg-pg7m",
    "GHSA-5v78-vjjq-j2fj",
    "GHSA-3j6c-526c-w465",
    "GHSA-q2rq-2r2v-2jm5",
    "GHSA-mjfw-qpmw-c8p9",
    "GHSA-mrhx-xw2w-4289",
    "GHSA-jxhj-jfw3-9f2v",
    "GHSA-pm92-hqc9-6v6p",
)

EXPECTED_CAPABILITY_KEYS = (
    "event_listen",
    "pr_checkout_worktree",
    "comment_attach",
    "logout_revokes_oauth",
    "sha256_repo",
    "pr_review_attach",
    "expiring_auth_default",
    "pr_comment_event_stream",
)


class GhVersionAndCapabilitiesTests(unittest.TestCase):
    def test_security_floor_constants_and_advisories(self):
        self.assertEqual(github_runtime.MIN_RECOMMENDED_GH_VERSION, (2, 108, 0))
        self.assertEqual(validate_setup.MIN_RECOMMENDED_GH_VERSION, (2, 108, 0))
        self.assertEqual(github_runtime.MIN_RECOMMENDED_GH_VERSION_STR, "2.108.0")
        self.assertEqual(github_runtime.GH_SECURITY_ADVISORIES_FIXED_IN_FLOOR, EXPECTED_ADVISORIES)
        self.assertEqual(len(github_runtime.GH_SECURITY_ADVISORIES_FIXED_IN_FLOOR), 9)
        self.assertEqual(tuple(github_runtime.GH_CAPABILITY_MIN_VERSIONS.keys()), EXPECTED_CAPABILITY_KEYS)

    def test_parse_gh_version_across_platforms_and_suffixes(self):
        cases = [
            (
                "gh version 2.96.0 (2026-07-02)\r\nhttps://github.com/cli/cli/releases/tag/v2.96.0\r\n",
                "2.96.0",
                (2, 96, 0),
                None,
                None,
            ),
            (
                "gh version 2.106.0 (2026-11-25)\nhttps://github.com/cli/cli/releases/tag/v2.106.0\n",
                "2.106.0",
                (2, 106, 0),
                None,
                None,
            ),
            (
                "gh version 2.107.0 (2026-12-10)\nhttps://github.com/cli/cli/releases/tag/v2.107.0\n",
                "2.107.0",
                (2, 107, 0),
                None,
                None,
            ),
            (
                "gh version 2.108.0 (2026-12-16)\nhttps://github.com/cli/cli/releases/tag/v2.108.0\n",
                "2.108.0",
                (2, 108, 0),
                None,
                None,
            ),
            (
                "gh version 2.108.0-rc.1 (2026-12-15)\n",
                "2.108.0-rc.1",
                (2, 108, 0),
                "rc.1",
                None,
            ),
            (
                "gh version 2.109.0-dev.4+git.abcdef1 (2026-12-19)\n",
                "2.109.0-dev.4+git.abcdef1",
                (2, 109, 0),
                "dev.4",
                "git.abcdef1",
            ),
            (
                "gh version 2.108.0+dfsg1-1 (Debian)\n",
                "2.108.0+dfsg1-1",
                (2, 108, 0),
                None,
                "dfsg1-1",
            ),
            (
                "gh version v2.108.0 (2026-12-16)\n",
                "2.108.0",
                (2, 108, 0),
                None,
                None,
            ),
        ]
        for raw, exp_ver, exp_tuple, exp_pre, exp_build in cases:
            with self.subTest(raw=raw.splitlines()[0]):
                parsed = github_runtime.parse_gh_version(raw)
                self.assertIsNotNone(parsed)
                self.assertEqual(parsed["version"], exp_ver)
                self.assertEqual(parsed["tuple"], exp_tuple)
                self.assertEqual(parsed["prerelease"], exp_pre)
                self.assertEqual(parsed["build"], exp_build)

    def test_parse_gh_version_rejects_dev_and_malformed_outputs(self):
        invalid_outputs = [
            None,
            "",
            "   \r\n",
            "gh version DEV (2026-12-01)\n",
            "gh version (devel)\n",
            "gh version dev\n",
            "gh version abc.def.ghi\n",
            "gh version 2.108.0abc\n",
            "gh version 2.108.0.1\n",
            "gh version 02.108.0\n",
            "unrelated tool 2.108.0\n",
            "not-gh version 2.108.0\n",
            "error: expected gh version 2.108.0\n",
            "https://github.com/cli/cli/releases/tag/v2.108.0\n",
        ]
        for raw in invalid_outputs:
            with self.subTest(raw=raw):
                self.assertIsNone(github_runtime.parse_gh_version(raw))

    def test_capability_flags_and_security_floor_thresholds(self):
        # (raw, event_listen, pr_checkout_worktree, comment_attach, logout_revokes_oauth,
        #  sha256_repo, pr_review_attach, expiring_auth_default, pr_comment_event_stream, floor)
        matrix = [
            ("gh version 2.96.0 (2026-07-02)", False, False, False, False, False, False, False, False, False),
            ("gh version 2.98.0 (2026-08-10)", True, False, False, False, False, False, False, False, False),
            ("gh version 2.100.0 (2026-09-10)", True, True, True, False, False, False, False, False, False),
            ("gh version 2.106.0-rc.1 (2026-11-20)", True, True, True, False, False, False, False, False, False),
            ("gh version 2.106.0 (2026-11-25)", True, True, True, True, False, False, False, False, False),
            ("gh version 2.107.0-rc.1 (2026-12-08)", True, True, True, True, False, False, False, False, False),
            ("gh version 2.107.0 (2026-12-10)", True, True, True, True, True, True, False, False, False),
            ("gh version 2.108.0-rc.1 (2026-12-15)", True, True, True, True, True, True, False, False, False),
            ("gh version 2.108.0 (2026-12-16)", True, True, True, True, True, True, True, True, True),
            ("gh version 2.108.0+dfsg1 (2026-12-16)", True, True, True, True, True, True, True, True, True),
            ("gh version 2.109.0-dev (2026-12-19)", True, True, True, True, True, True, True, True, True),
            ("gh version 2.109.1 (2026-12-20)", True, True, True, True, True, True, True, True, True),
            ("gh version DEV", False, False, False, False, False, False, False, False, False),
        ]
        for raw, ev, wt, att, rev, sha256, rev_att, exp_auth, pr_evt, floor in matrix:
            with self.subTest(raw=raw):
                parsed = github_runtime.parse_gh_version(raw)
                caps = github_runtime.gh_capabilities_for_version(parsed)
                self.assertEqual(caps, {
                    "event_listen": ev,
                    "pr_checkout_worktree": wt,
                    "comment_attach": att,
                    "logout_revokes_oauth": rev,
                    "sha256_repo": sha256,
                    "pr_review_attach": rev_att,
                    "expiring_auth_default": exp_auth,
                    "pr_comment_event_stream": pr_evt,
                })
                self.assertEqual(
                    github_runtime.gh_version_at_least(parsed, github_runtime.MIN_RECOMMENDED_GH_VERSION),
                    floor,
                )

    def _run_validate_with_gh(
        self,
        gh_installed: bool,
        raw_output: str | None,
        *,
        offline: bool = True,
        auth_ok: bool = False,
        allow_missing_gh_auth: bool = False,
    ) -> tuple[dict, Path]:
        root_dir = tempfile.TemporaryDirectory()
        self.addCleanup(root_dir.cleanup)
        root = Path(root_dir.name)
        env = {
            "LEGENDS_GITHUB_OFFLINE": "1" if offline else "0",
            "LEGENDS_GITHUB_HOME": str(root / "state"),
            "GITHUB_AUDIT_DIR": str(root / "cache"),
        }
        parsed = github_runtime.parse_gh_version(raw_output) if (gh_installed and raw_output is not None) else None
        with (
            patch.dict(os.environ, env),
            patch.object(validate_setup, "have_command", side_effect=lambda name: name in {"git"} or (name == "gh" and gh_installed)),
            patch.object(validate_setup, "repo_slug_from_git", return_value="avalonreset/legends-github"),
            patch.object(validate_setup, "pillow_available", return_value=False),
            patch.object(validate_setup, "gh_auth_ok", return_value=auth_ok),
            patch.object(validate_setup, "gh_cli_version", return_value=parsed) as version_probe,
        ):
            payload = validate_setup.validate_setup(
                root,
                mode="portable",
                allow_missing_gh_auth=allow_missing_gh_auth,
            )
            if not gh_installed:
                version_probe.assert_not_called()
            else:
                version_probe.assert_called_once()
        return payload, root

    def test_validate_setup_old_gh_2_96_0_emits_security_advisory_and_stays_ready_offline(self):
        payload, root = self._run_validate_with_gh(
            True,
            "gh version 2.96.0 (2026-07-02)\r\nhttps://github.com/cli/cli/releases/tag/v2.96.0\r\n",
            offline=True,
        )
        self.assertTrue(payload["ready"])
        self.assertTrue(payload["offline"])
        self.assertEqual(payload["gh_version"], "2.96.0")
        self.assertEqual(payload["gh_min_recommended_version"], "2.108.0")
        self.assertFalse(payload["gh_version_meets_security_floor"])
        self.assertEqual(payload["capabilities"]["github_cli_ready"], True)
        for cap in EXPECTED_CAPABILITY_KEYS:
            self.assertEqual(payload["capabilities"][cap], False, cap)

        advisory = payload["gh_security_advisory"]
        self.assertIsNotNone(advisory)
        self.assertEqual(advisory["severity"], "warning")
        self.assertEqual(advisory["installed_version"], "2.96.0")
        self.assertEqual(advisory["min_recommended_version"], "2.108.0")
        self.assertEqual(tuple(advisory["advisories"]), EXPECTED_ADVISORIES)
        self.assertIn("9 security advisories", advisory["message"])
        for ghsa in EXPECTED_ADVISORIES:
            self.assertIn(ghsa, advisory["message"])
        self.assertIn(advisory["message"], payload["warnings"])

        floor_checks = [c for c in payload["checks"] if c["label"] == "GitHub CLI version meets security floor"]
        self.assertEqual(len(floor_checks), 1)
        self.assertFalse(floor_checks[0]["passed"])
        self.assertIn("2.96.0", floor_checks[0]["detail"])
        self.assertIn("9 advisories", floor_checks[0]["detail"])

        setup_cache = json.loads((root / "state" / "setup.json").read_text(encoding="utf-8"))
        self.assertEqual(setup_cache["gh_version"], "2.96.0")
        self.assertFalse(setup_cache["gh_version_meets_security_floor"])

    def test_validate_setup_2_106_0_and_2_107_0_warn_below_2_108_0_floor(self):
        p106, _ = self._run_validate_with_gh(True, "gh version 2.106.0 (2026-11-25)\n", offline=True)
        self.assertTrue(p106["ready"])
        self.assertFalse(p106["gh_version_meets_security_floor"])
        self.assertIsNotNone(p106["gh_security_advisory"])
        self.assertTrue(p106["capabilities"]["logout_revokes_oauth"])
        self.assertFalse(p106["capabilities"]["sha256_repo"])
        self.assertFalse(p106["capabilities"]["pr_review_attach"])
        self.assertFalse(p106["capabilities"]["expiring_auth_default"])
        self.assertFalse(p106["capabilities"]["pr_comment_event_stream"])

        p107, _ = self._run_validate_with_gh(True, "gh version 2.107.0 (2026-12-10)\n", offline=True)
        self.assertTrue(p107["ready"])
        self.assertFalse(p107["gh_version_meets_security_floor"])
        self.assertIsNotNone(p107["gh_security_advisory"])
        self.assertTrue(p107["capabilities"]["logout_revokes_oauth"])
        self.assertTrue(p107["capabilities"]["sha256_repo"])
        self.assertTrue(p107["capabilities"]["pr_review_attach"])
        self.assertFalse(p107["capabilities"]["expiring_auth_default"])
        self.assertFalse(p107["capabilities"]["pr_comment_event_stream"])

    def test_validate_setup_exact_2_108_0_and_newer_pass_security_floor(self):
        for raw, expected in (
            ("gh version 2.108.0 (2026-12-16)\n", "2.108.0"),
            ("gh version 2.108.1 (2026-12-18)\n", "2.108.1"),
            ("gh version 2.109.0-dev+abc (2026-12-19)\n", "2.109.0-dev+abc"),
        ):
            with self.subTest(expected=expected):
                payload, _ = self._run_validate_with_gh(True, raw, offline=True)
                self.assertTrue(payload["ready"])
                self.assertEqual(payload["gh_version"], expected)
                self.assertTrue(payload["gh_version_meets_security_floor"])
                self.assertIsNone(payload["gh_security_advisory"])
                for cap in EXPECTED_CAPABILITY_KEYS:
                    self.assertTrue(payload["capabilities"][cap], cap)
                floor_checks = [c for c in payload["checks"] if c["label"] == "GitHub CLI version meets security floor"]
                self.assertEqual(len(floor_checks), 1)
                self.assertTrue(floor_checks[0]["passed"])
                self.assertFalse(any("GHSA-" in w for w in payload["warnings"]))

    def test_validate_setup_online_unauthenticated_expiring_token_warning(self):
        p108, _ = self._run_validate_with_gh(
            True,
            "gh version 2.108.0 (2026-12-16)\n",
            offline=False,
            auth_ok=False,
        )
        self.assertTrue(p108["ready"])
        auth_warnings = [w for w in p108["warnings"] if w.startswith("GitHub CLI is not authenticated")]
        self.assertEqual(len(auth_warnings), 1)
        self.assertIn("expiring", auth_warnings[0])
        self.assertIn("GH_TOKEN", auth_warnings[0])
        self.assertIn("--no-expiring", auth_warnings[0])

        p106, _ = self._run_validate_with_gh(
            True,
            "gh version 2.106.0 (2026-11-25)\n",
            offline=False,
            auth_ok=False,
        )
        auth_warnings_106 = [w for w in p106["warnings"] if w.startswith("GitHub CLI is not authenticated")]
        self.assertEqual(len(auth_warnings_106), 1)
        self.assertNotIn("--no-expiring", auth_warnings_106[0])

        p108_allowed, _ = self._run_validate_with_gh(
            True,
            "gh version 2.108.0 (2026-12-16)\n",
            offline=False,
            auth_ok=False,
            allow_missing_gh_auth=True,
        )
        self.assertFalse(any(w.startswith("GitHub CLI is not authenticated") for w in p108_allowed["warnings"]))

    def test_validate_setup_dev_rc_and_malformed_gh_outputs(self):
        # Pre-release of 2.108.0 has 2.98/2.100/2.106/2.107 capabilities but does not meet stable 2.108.0 floor.
        rc_payload, _ = self._run_validate_with_gh(True, "gh version 2.108.0-rc.1 (2026-12-15)\n")
        self.assertTrue(rc_payload["ready"])
        self.assertEqual(rc_payload["gh_version"], "2.108.0-rc.1")
        self.assertFalse(rc_payload["gh_version_meets_security_floor"])
        self.assertIsNotNone(rc_payload["gh_security_advisory"])
        self.assertTrue(rc_payload["capabilities"]["event_listen"])
        self.assertTrue(rc_payload["capabilities"]["pr_checkout_worktree"])
        self.assertTrue(rc_payload["capabilities"]["comment_attach"])
        self.assertTrue(rc_payload["capabilities"]["logout_revokes_oauth"])
        self.assertTrue(rc_payload["capabilities"]["sha256_repo"])
        self.assertTrue(rc_payload["capabilities"]["pr_review_attach"])
        self.assertFalse(rc_payload["capabilities"]["expiring_auth_default"])
        self.assertFalse(rc_payload["capabilities"]["pr_comment_event_stream"])

        # Unparseable DEV / malformed build reports honest warning without crashing.
        for bad in ("gh version DEV (2026-12-01)\n", "not a gh version"):
            with self.subTest(bad=bad):
                bad_payload, _ = self._run_validate_with_gh(True, bad)
                self.assertTrue(bad_payload["ready"])
                self.assertIsNone(bad_payload["gh_version"])
                self.assertFalse(bad_payload["gh_version_meets_security_floor"])
                self.assertIsNotNone(bad_payload["gh_security_advisory"])
                self.assertIsNone(bad_payload["gh_security_advisory"]["installed_version"])
                self.assertEqual(tuple(bad_payload["gh_security_advisory"]["advisories"]), EXPECTED_ADVISORIES)
                self.assertIn("9 advisories", bad_payload["gh_security_advisory"]["message"])
                self.assertIn(bad_payload["gh_security_advisory"]["message"], bad_payload["warnings"])
                for cap in EXPECTED_CAPABILITY_KEYS:
                    self.assertFalse(bad_payload["capabilities"][cap], cap)

    def test_validate_setup_missing_gh_reports_clean_false_capabilities(self):
        payload, _ = self._run_validate_with_gh(False, None, offline=True)
        self.assertTrue(payload["ready"])
        self.assertIsNone(payload["gh_version"])
        self.assertFalse(payload["gh_version_meets_security_floor"])
        self.assertIsNone(payload["gh_security_advisory"])
        self.assertFalse(payload["capabilities"]["github_cli_ready"])
        for cap in EXPECTED_CAPABILITY_KEYS:
            self.assertFalse(payload["capabilities"][cap], cap)
        self.assertFalse(any(c["label"] == "GitHub CLI version meets security floor" for c in payload["checks"]))
        self.assertTrue(any("GitHub CLI is not installed" in w for w in payload["warnings"]))

    def test_valid_git_ref_accepts_sha256_64_hex_and_rejects_leading_dash(self):
        sha256_commit = "a" * 64
        self.assertEqual(github_runtime.valid_git_ref(sha256_commit), sha256_commit)
        self.assertEqual(github_runtime.valid_git_ref("-oProxyCommand=bad"), "")
        self.assertEqual(github_runtime.valid_repo_slug("-bad/repo"), "")
        self.assertEqual(github_runtime.valid_owner("-bad"), "")

    def test_dataforseo_requirements_pin_matches_0_2_0_commit_and_sha256_format(self):
        req_text = (ROOT / "requirements-dataforseo.txt").read_text(encoding="utf-8")
        self.assertIn("05ae07590b40a9196eb5002884ba833a1a12b044.zip#sha256=", req_text)
        self.assertRegex(
            req_text,
            re.compile(r"legends-dataforseo @ https://github\.com/avalonreset/legends-dataforseo/archive/[0-9a-f]{40}\.zip#sha256=[0-9a-f]{64}"),
        )

    def test_gh_cli_version_output_sets_no_update_notifier_and_handles_failures(self):
        completed = subprocess.CompletedProcess(["/usr/bin/gh", "--version"], 0, "gh version 2.108.0 (2026-12-16)\n", "")
        with (
            patch.object(github_runtime.shutil, "which", return_value="/usr/bin/gh"),
            patch.object(github_runtime.subprocess, "run", return_value=completed) as mock_run,
        ):
            out = github_runtime.gh_cli_version_output()
            self.assertEqual(out, "gh version 2.108.0 (2026-12-16)\n")
            kwargs = mock_run.call_args.kwargs
            self.assertEqual(kwargs["env"]["GH_NO_UPDATE_NOTIFIER"], "1")
            self.assertNotIn("shell", kwargs)

        with patch.object(github_runtime.shutil, "which", return_value=None):
            self.assertIsNone(github_runtime.gh_cli_version_output())

        for exc in (subprocess.TimeoutExpired(["gh", "--version"], 10), OSError("exec error")):
            with (
                patch.object(github_runtime.shutil, "which", return_value="/usr/bin/gh"),
                patch.object(github_runtime.subprocess, "run", side_effect=exc),
            ):
                self.assertIsNone(github_runtime.gh_cli_version_output())

        failed = subprocess.CompletedProcess(["/usr/bin/gh", "--version"], 1, "", "error")
        with (
            patch.object(github_runtime.shutil, "which", return_value="/usr/bin/gh"),
            patch.object(github_runtime.subprocess, "run", return_value=failed),
        ):
            self.assertIsNone(github_runtime.gh_cli_version_output())

    def test_cli_version_and_offline_verify_contract(self):
        ver_proc = subprocess.run(
            [sys.executable, str(ROOT / "legends_github.py"), "--version"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(ver_proc.returncode, 0, ver_proc.stderr)
        expected_version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(ver_proc.stdout.strip(), f"legends-github {expected_version}")

        with tempfile.TemporaryDirectory() as artifacts:
            verify_proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "legends_github.py"),
                    "--offline",
                    "--artifacts-dir",
                    artifacts,
                    "verify",
                    "--path",
                    str(ROOT),
                ],
                capture_output=True,
                text=True,
            )
        self.assertEqual(verify_proc.returncode, 0, verify_proc.stderr)
        payload = json.loads(verify_proc.stdout)
        self.assertEqual(payload["operation"], "verify")
        self.assertTrue(payload["ready"])
        self.assertTrue(payload["offline"])
        self.assertEqual(payload["gh_min_recommended_version"], "2.108.0")
        self.assertIn("gh_version_meets_security_floor", payload)
        for cap in EXPECTED_CAPABILITY_KEYS:
            self.assertIsInstance(payload["capabilities"][cap], bool)


if __name__ == "__main__":
    unittest.main()
