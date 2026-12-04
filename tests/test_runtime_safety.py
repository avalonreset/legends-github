import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "github" / "scripts"))
import cache_state
import github_runtime
import runtime_paths
import validate_setup

class RuntimeSafetyTests(unittest.TestCase):
    def test_external_cache_does_not_edit_target_gitignore(self):
        with tempfile.TemporaryDirectory() as root:
            repo = Path(root) / "repo"; repo.mkdir()
            ignore = repo / ".gitignore"; ignore.write_text("user-owned\n")
            external = Path(root) / "external"
            with patch.dict(os.environ, {"GITHUB_AUDIT_DIR": str(external)}):
                path = cache_state.write_repo_cache(repo, "test.json", {"ok": True})
            self.assertEqual(ignore.read_text(), "user-owned\n")
            self.assertEqual(path.parent, external)
            self.assertTrue(json.loads(path.read_text())["ok"])
            self.assertEqual(list(repo.iterdir()), [ignore])

    def test_default_cache_does_not_create_gitignore(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {}, clear=True):
            repo = Path(root)
            cache_state.write_repo_cache(repo, "test.json", {"ok": True})
            self.assertFalse((repo / ".gitignore").exists())

    def test_failed_atomic_write_preserves_original(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "cache.json"; path.write_text('{"old":true}')
            with patch.object(cache_state.os, "replace", side_effect=OSError("failure")):
                with self.assertRaises(OSError):
                    cache_state._atomic_json(path, {"new": True})
            self.assertEqual(json.loads(path.read_text()), {"old": True})
            self.assertEqual(list(Path(root).iterdir()), [path])

    def test_offline_blocks_github_subprocess(self):
        with patch.dict(os.environ, {"LEGENDS_GITHUB_OFFLINE": "1"}), patch.object(github_runtime.subprocess, "run") as run:
            self.assertFalse(github_runtime.gh_auth_ok())
            result = github_runtime.run_command(["gh", "repo", "view"], check=False)
            self.assertEqual(result.returncode, 125)
            run.assert_not_called()

    def test_portable_readiness_without_host_or_providers(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {"LEGENDS_GITHUB_OFFLINE": "1", "LEGENDS_GITHUB_HOME": str(Path(root)/"state"), "GITHUB_AUDIT_DIR": str(Path(root)/"cache")}):
            with patch.object(validate_setup, "have_command", side_effect=lambda name: name == "git"), patch.object(validate_setup, "repo_slug_from_git", return_value=None), patch.object(validate_setup, "pillow_available", return_value=False):
                for mode in ("portable", "cli", "api", "both"):
                    result = validate_setup.validate_setup(Path(root), mode=mode)
                    self.assertTrue(result["ready"], result)
                    self.assertFalse(result["capabilities"]["github_metadata_ready"])
                    self.assertFalse(any("Installed skill" in c["label"] for c in result["checks"]))

    def test_capabilities_does_not_require_target_repo(self):
        with tempfile.TemporaryDirectory() as root:
            p = subprocess.run([sys.executable, str(ROOT/"legends_github.py"), "capabilities"], cwd=root, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertFalse(json.loads(p.stdout)["requires_llm_provider"])

    def test_offline_rejects_remote_mutation(self):
        cases = [
            ["--offline", "meta", "--apply"],
            ["--offline", "release", "--create-release"],
            ["--offline", "release", "--publish"],
            ["--offline", "research", "--path", str(ROOT), "--keyword", "github seo", "--execute", "--confirm-cost-usd", "1.0"],
        ]
        for args in cases:
            with self.subTest(args=args):
                p = subprocess.run([sys.executable, str(ROOT / "legends_github.py"), *args], capture_output=True, text=True)
                self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
                self.assertTrue(json.loads(p.stdout)["error"])

        env = dict(os.environ)
        env["LEGENDS_GITHUB_OFFLINE"] = "1"
        p_headless = subprocess.run(
            [
                sys.executable,
                str(ROOT / "github" / "scripts" / "run_headless.py"),
                "research",
                "--path",
                str(ROOT),
                "--keyword",
                "github seo",
                "--execute",
                "--confirm-cost-usd",
                "1.0",
            ],
            capture_output=True,
            text=True,
            env=env,
        )
        self.assertEqual(p_headless.returncode, 2, p_headless.stdout + p_headless.stderr)
        self.assertTrue(json.loads(p_headless.stdout)["error"])

    def test_artifacts_dir_rejects_symlink_or_junction(self):
        with tempfile.TemporaryDirectory() as root:
            base = Path(root)
            target_dir = base / "target"
            target_dir.mkdir()
            link_dir = base / "artifacts-link"
            if os.name == "nt":
                import _winapi

                _winapi.CreateJunction(str(target_dir), str(link_dir))
            else:
                link_dir.symlink_to(target_dir, target_is_directory=True)
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "legends_github.py"),
                    "--offline",
                    "--artifacts-dir",
                    str(link_dir),
                    "verify",
                    "--path",
                    str(ROOT),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["error"])
            self.assertRegex(payload["message"].lower(), r"symlink|junction|reparse")
            self.assertEqual(list(target_dir.iterdir()), [])

    def test_gh_release_rows_and_audit_label_only_actual_latest_release(self):
        import audit_evidence
        import audit_repo

        raw_rows = [
            {"tagName": "v0.3.0-rc1", "name": "RC 1", "isDraft": False, "isPrerelease": True, "isLatest": False, "publishedAt": "2026-12-03T00:00:00Z"},
            {"tagName": "v0.2.6", "name": "v0.2.6", "isDraft": False, "isPrerelease": False, "isLatest": True, "publishedAt": "2026-11-22T00:00:00Z"},
            {"tagName": "v0.2.5", "name": "v0.2.5", "isDraft": False, "isPrerelease": False, "isLatest": False, "publishedAt": "2026-11-21T00:00:00Z"},
            {"tagName": "v0.2.4", "name": "Draft", "isDraft": True, "isPrerelease": False, "isLatest": False, "publishedAt": ""},
        ]
        with (
            patch.object(github_runtime, "gh_auth_ok", return_value=True),
            patch.object(
                github_runtime,
                "run_command",
                return_value=subprocess.CompletedProcess(["gh"], 0, json.dumps(raw_rows), ""),
            ) as mock_run,
        ):
            rows = github_runtime.gh_release_rows("avalonreset/legends-github", limit=5)
        self.assertIn("isLatest", " ".join(mock_run.call_args.args[0]))
        self.assertEqual(
            [(r["tag"], r["type"]) for r in rows],
            [
                ("v0.3.0-rc1", "Pre-release"),
                ("v0.2.6", "Latest"),
                ("v0.2.5", "Release"),
                ("v0.2.4", "Draft"),
            ],
        )

        # Verify audit_evidence queries isLatest and audit_repo preserves exact labels.
        with (
            patch.dict(os.environ, {"LEGENDS_GITHUB_OFFLINE": "0"}),
            patch.object(audit_evidence, "have_command", return_value=True),
            patch.object(
                audit_evidence,
                "run_command",
                side_effect=[
                    subprocess.CompletedProcess(["gh"], 0, "ok", ""),
                    subprocess.CompletedProcess(["gh"], 0, "{}", ""),
                    subprocess.CompletedProcess(["gh"], 0, json.dumps(raw_rows), ""),
                ],
            ) as audit_run,
        ):
            remote = audit_evidence.collect_remote("avalonreset/legends-github", "2026-12-03T00:00:00Z")
        release_cmd = audit_run.call_args_list[2].args[0]
        self.assertIn("isLatest", " ".join(release_cmd))
        with tempfile.TemporaryDirectory() as root:
            repo = Path(root)
            (repo / "README.md").write_text("# Demo\n", encoding="utf-8")
            git_obs = {
                "tags": audit_evidence.observation("git:tags", "2026-12-03T00:00:00Z", ["v0.2.6"]),
                "recent_commit": audit_evidence.observation("git:commit", "2026-12-03T00:00:00Z", "2026-12-03T00:00:00Z"),
            }
            with (
                patch.object(audit_repo, "repo_slug_from_git", return_value="avalonreset/legends-github"),
                patch.object(audit_repo, "collect_remote", return_value=remote),
                patch.object(audit_repo, "collect_git", return_value=git_obs),
            ):
                bundle = audit_repo.run_audit(repo)
        self.assertEqual(
            [(r["tag"], r["type"]) for r in bundle.audit_data["releases"]],
            [
                ("v0.3.0-rc1", "Pre-release"),
                ("v0.2.6", "Latest"),
                ("v0.2.5", "Release"),
                ("v0.2.4", "Draft"),
            ],
        )

    def test_dataforseo_runtime_ready_tracks_python_package_not_node(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(
            os.environ,
            {
                "LEGENDS_GITHUB_OFFLINE": "1",
                "LEGENDS_GITHUB_HOME": str(Path(root) / "state"),
                "GITHUB_AUDIT_DIR": str(Path(root) / "cache"),
            },
        ):
            # Node/npx present but legends_dataforseo absent -> False.
            with (
                patch.object(validate_setup, "have_command", side_effect=lambda name: name in {"git", "node", "npx"}),
                patch.object(validate_setup, "repo_slug_from_git", return_value=None),
                patch.object(validate_setup, "pillow_available", return_value=False),
                patch.object(validate_setup, "dataforseo_available", return_value=False),
            ):
                absent = validate_setup.validate_setup(Path(root), mode="portable")
            self.assertTrue(absent["ready"])
            self.assertFalse(absent["capabilities"]["dataforseo_runtime_ready"])
            self.assertTrue(any(c["label"] == "Node.js installed" for c in absent["checks"]))

            # Node/npx absent but legends_dataforseo present -> True.
            with (
                patch.object(validate_setup, "have_command", side_effect=lambda name: name == "git"),
                patch.object(validate_setup, "repo_slug_from_git", return_value=None),
                patch.object(validate_setup, "pillow_available", return_value=False),
                patch.object(validate_setup, "dataforseo_available", return_value=True),
            ):
                present = validate_setup.validate_setup(Path(root), mode="portable")
            self.assertTrue(present["ready"])
            self.assertTrue(present["capabilities"]["dataforseo_runtime_ready"])

    def test_validators_reject_option_injection_and_traversal(self):
        self.assertEqual(github_runtime.valid_repo_slug("avalonreset/legends-github"), "avalonreset/legends-github")
        self.assertEqual(github_runtime.valid_repo_slug("--repo=evil/target"), "")
        self.assertEqual(github_runtime.valid_repo_slug("owner/../evil"), "")
        self.assertEqual(github_runtime.valid_owner("avalonreset"), "avalonreset")
        self.assertEqual(github_runtime.valid_owner("--jq=.token"), "")
        self.assertEqual(github_runtime.valid_git_ref("v0.2.6"), "v0.2.6")
        self.assertEqual(github_runtime.valid_git_ref("--output=/tmp/pwn"), "")
        self.assertEqual(github_runtime.valid_discussion_slug("q-a"), "q-a")
        self.assertEqual(github_runtime.valid_discussion_slug("../../workflows/pwn"), "")

    def test_release_uses_notes_file_and_redacts_stderr(self):
        import release_repo
        with patch.object(release_repo, "run_command") as mock_run:
            mock_run.return_value = subprocess.CompletedProcess(["gh"], 1, stdout="", stderr="secret-token-leak")
            res = release_repo.create_github_release("avalonreset/legends-github", "v0.2.6", "Release", "Release notes", False)
            self.assertEqual(res["status"], "failed")
            self.assertNotIn("secret-token-leak", res["stderr"])
            cmd = mock_run.call_args[0][0]
            self.assertIn("--notes-file", cmd)
            self.assertNotIn("--notes", cmd)

    def test_safe_local_path_allows_onedrive_non_surrogates_and_rejects_surrogates(self):
        with tempfile.TemporaryDirectory() as root:
            target = Path(root) / "project"
            target.mkdir()

            # Non-surrogate reparse points (OneDrive, WOF, ProjFS, Dedup) must be allowed.
            for label, tag in (
                ("OneDrive", 0x9000001A),
                ("WOF", 0x80000017),
                ("ProjFS", 0x8000001C),
                ("Dedup", 0x80000013),
            ):
                with self.subTest(label=label, tag=hex(tag)):
                    fake_stat = SimpleNamespace(
                        st_mode=stat.S_IFDIR | 0o755,
                        st_file_attributes=0x410,
                        st_reparse_tag=tag,
                    )
                    with patch.object(Path, "lstat", return_value=fake_stat):
                        resolved = github_runtime.safe_local_path(target)
                    self.assertEqual(resolved, target.absolute())

            # Name-surrogate reparse points (NTFS junction, Windows symlink) and unknown fallback must be rejected.
            for label, tag in (
                ("Junction", 0xA0000003),
                ("Symlink", 0xA000000C),
                ("UnknownTagFallback", 0),
            ):
                with self.subTest(label=label, tag=hex(tag)):
                    fake_stat = SimpleNamespace(
                        st_mode=stat.S_IFDIR | 0o755,
                        st_file_attributes=0x410,
                        st_reparse_tag=tag,
                    )
                    with patch.object(Path, "lstat", return_value=fake_stat):
                        with self.assertRaisesRegex(ValueError, "reparse point"):
                            github_runtime.safe_local_path(target)

    def test_env_cache_overrides_reject_symlink_or_junction(self):
        with tempfile.TemporaryDirectory() as root:
            base = Path(root)
            repo = base / "repo"
            repo.mkdir()
            target_dir = base / "target"
            target_dir.mkdir()
            link_dir = base / "link"
            if os.name == "nt":
                import _winapi

                _winapi.CreateJunction(str(target_dir), str(link_dir))
            else:
                link_dir.symlink_to(target_dir, target_is_directory=True)

            with patch.dict(os.environ, {"GITHUB_AUDIT_DIR": str(link_dir)}):
                with self.assertRaisesRegex(ValueError, r"symlink|junction|reparse"):
                    runtime_paths.repo_cache_dir(repo)
                with self.assertRaisesRegex(ValueError, r"symlink|junction|reparse"):
                    cache_state.probe_repo_cache(repo)
                with self.assertRaisesRegex(ValueError, r"symlink|junction|reparse"):
                    validate_setup.validate_setup(repo, mode="portable")

            with patch.dict(os.environ, {"LEGENDS_GITHUB_HOME": str(link_dir)}):
                with self.assertRaisesRegex(ValueError, r"symlink|junction|reparse"):
                    runtime_paths.github_home()
                with self.assertRaisesRegex(ValueError, r"symlink|junction|reparse"):
                    cache_state.write_setup_cache(ok=True)

            self.assertEqual(list(target_dir.iterdir()), [])

if __name__ == "__main__":
    unittest.main()
