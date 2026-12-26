import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class PortableEntrypointTests(unittest.TestCase):
    def test_help_from_unrelated_directory(self):
        with tempfile.TemporaryDirectory() as cwd:
            result = subprocess.run([sys.executable, str(ROOT / "legends_github.py"), "--help"], cwd=cwd, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("cache-status", result.stdout)

    def test_artifacts_dir_with_social_preview_and_help_from_unrelated_directory(self):
        with tempfile.TemporaryDirectory() as cwd:
            base = Path(cwd)
            artifacts = base / "artifacts"
            out_receipt = base / "social-preview.json"
            help_res = subprocess.run(
                [sys.executable, str(ROOT / "legends_github.py"), "--artifacts-dir", str(artifacts), "--help"],
                cwd=cwd,
                capture_output=True,
                text=True,
            )
            self.assertEqual(help_res.returncode, 0, help_res.stdout + help_res.stderr)
            self.assertIn("social-preview", help_res.stdout)

            wf_help_res = subprocess.run(
                [sys.executable, str(ROOT / "legends_github.py"), "--artifacts-dir", str(artifacts), "verify", "--help"],
                cwd=cwd,
                capture_output=True,
                text=True,
            )
            self.assertEqual(wf_help_res.returncode, 0, wf_help_res.stdout + wf_help_res.stderr)
            self.assertIn("--mode", wf_help_res.stdout)

            sp_res = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "legends_github.py"),
                    "--offline",
                    "--artifacts-dir",
                    str(artifacts),
                    "social-preview",
                    "--repo",
                    "avalonreset/legends-github",
                    "--image",
                    str(ROOT / "assets" / "social-preview.png"),
                    "--output",
                    str(out_receipt),
                ],
                cwd=cwd,
                capture_output=True,
                text=True,
            )
            self.assertEqual(sp_res.returncode, 0, sp_res.stdout + sp_res.stderr)
            payload = json.loads(sp_res.stdout)
            self.assertEqual(payload["status"], "prepared")
            self.assertTrue(out_receipt.is_file())

            # Symlink/junction rejection on --artifacts-dir must still apply for social-preview.
            target_dir = base / "target"
            target_dir.mkdir()
            link_dir = base / "artifacts-link"
            if os.name == "nt":
                import _winapi

                _winapi.CreateJunction(str(target_dir), str(link_dir))
            else:
                link_dir.symlink_to(target_dir, target_is_directory=True)
            bad_res = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "legends_github.py"),
                    "--offline",
                    "--artifacts-dir",
                    str(link_dir),
                    "social-preview",
                    "--repo",
                    "avalonreset/legends-github",
                    "--image",
                    str(ROOT / "assets" / "social-preview.png"),
                ],
                cwd=cwd,
                capture_output=True,
                text=True,
            )
            self.assertEqual(bad_res.returncode, 1, bad_res.stdout + bad_res.stderr)
            bad_payload = json.loads(bad_res.stdout)
            self.assertTrue(bad_payload["error"])
            self.assertRegex(bad_payload["message"].lower(), r"symlink|junction|reparse")

    def test_workflow_help_routes_to_existing_contract(self):
        for command in ("verify", "audit", "research", "discover", "seo", "meta", "community", "legal", "readme", "release", "empire", "lists", "cache-status"):
            with self.subTest(command=command):
                result = subprocess.run([sys.executable, str(ROOT / "legends_github.py"), command, "--help"], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("--path", result.stdout)

    def test_capabilities_lists_all_workflows_including_lists(self):
        result = subprocess.run([sys.executable, str(ROOT / "legends_github.py"), "capabilities"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertIn("lists", payload["workflows"])
        self.assertIn("--apply", payload["workflows"]["lists"]["mutation_flags"])

    def test_unknown_operation_fails(self):
        result = subprocess.run([sys.executable, str(ROOT / "legends_github.py"), "not-a-workflow"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)

    def test_both_runner_paths_work(self):
        for runner in (ROOT / "github/scripts/run_headless.py", ROOT / "scripts/run_headless.py"):
            with self.subTest(runner=str(runner)):
                result = subprocess.run([sys.executable, str(runner), "verify", "--help"], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("--mode", result.stdout)

if __name__ == "__main__":
    unittest.main()
