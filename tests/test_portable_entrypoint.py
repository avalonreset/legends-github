import json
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
