"""Unit tests for the GitHub Star Lists (lists_repo) workflow."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "github" / "scripts"))

import lists_repo


class ListsRepoTests(unittest.TestCase):
    def setUp(self):
        self.sample_viewer_lists = [
            {
                "id": "UL_cto_legends",
                "name": "cto-legends",
                "slug": "cto-legends",
                "description": "the legends ecosystem",
                "is_private": False,
                "total_count": 2,
                "url": "https://github.com/stars/avalonreset/lists/cto-legends",
                "items": [
                    {
                        "id": "R_astro",
                        "name": "legends-astro",
                        "repo": "avalonreset/legends-astro",
                        "description": "Astro v7 CLI",
                        "url": "https://github.com/avalonreset/legends-astro",
                        "stars": 1,
                        "viewer_has_starred": True,
                    },
                    {
                        "id": "R_legacy",
                        "name": "legends-seo-dungeon",
                        "repo": "avalonreset/legends-seo-dungeon",
                        "description": "Legacy game",
                        "url": "https://github.com/avalonreset/legends-seo-dungeon",
                        "stars": 4,
                        "viewer_has_starred": True,
                    },
                ],
            },
            {
                "id": "UL_favorites",
                "name": "favorites",
                "slug": "favorites",
                "description": "other favorites",
                "is_private": False,
                "total_count": 1,
                "url": "https://github.com/stars/avalonreset/lists/favorites",
                "items": [
                    {
                        "id": "R_legacy",
                        "name": "legends-seo-dungeon",
                        "repo": "avalonreset/legends-seo-dungeon",
                        "description": "Legacy game",
                        "url": "https://github.com/avalonreset/legends-seo-dungeon",
                        "stars": 4,
                        "viewer_has_starred": True,
                    },
                ],
            },
        ]
        self.public_repos = [
            {
                "id": "R_router",
                "name": "cto-legends",
                "repo": "avalonreset/cto-legends",
                "description": "Master router",
                "url": "https://github.com/avalonreset/cto-legends",
                "stars": 7,
                "viewer_has_starred": True,
                "is_archived": False,
            },
            {
                "id": "R_astro",
                "name": "legends-astro",
                "repo": "avalonreset/legends-astro",
                "description": "Astro v7 CLI",
                "url": "https://github.com/avalonreset/legends-astro",
                "stars": 1,
                "viewer_has_starred": True,
                "is_archived": False,
            },
            {
                "id": "R_buzz",
                "name": "legends-buzz",
                "repo": "avalonreset/legends-buzz",
                "description": "Buzz relay CLI",
                "url": "https://github.com/avalonreset/legends-buzz",
                "stars": 0,
                "viewer_has_starred": False,
                "is_archived": False,
            },
            {
                "id": "R_legacy",
                "name": "legends-seo-dungeon",
                "repo": "avalonreset/legends-seo-dungeon",
                "description": "Legacy game",
                "url": "https://github.com/avalonreset/legends-seo-dungeon",
                "stars": 4,
                "viewer_has_starred": True,
                "is_archived": False,
            },
        ]

    def test_membership_map_tracks_multiple_lists(self):
        mapping = lists_repo.build_existing_membership_map(self.sample_viewer_lists)
        self.assertEqual(mapping["avalonreset/legends-astro"], ["UL_cto_legends"])
        self.assertEqual(mapping["avalonreset/legends-seo-dungeon"], ["UL_cto_legends", "UL_favorites"])

    def test_plan_filters_excludes_and_identifies_missing_stars(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            with (
                patch.object(
                    lists_repo,
                    "fetch_viewer_and_owner_lists",
                    return_value=("avalonreset", self.sample_viewer_lists, "avalonreset", self.sample_viewer_lists, []),
                ),
                patch.object(lists_repo, "fetch_owner_public_repos", return_value=self.public_repos),
                patch.object(lists_repo, "offline_mode", return_value=False),
            ):
                bundle = lists_repo.run_lists(
                    root,
                    username="avalonreset",
                    name="cto-legends",
                    prefixes=["cto-legends", "legends-"],
                    excludes=["legends-seo-dungeon"],
                    exact=True,
                    reorder=True,
                    apply=False,
                )
        target = bundle.lists_data["target_list"]
        self.assertIsNotNone(target)
        self.assertEqual(
            [r["repo"] for r in target["desired_repos"]],
            ["avalonreset/cto-legends", "avalonreset/legends-astro", "avalonreset/legends-buzz"],
        )
        self.assertEqual(target["repos_to_star"], ["avalonreset/legends-buzz"])
        self.assertEqual(target["repos_to_remove"], ["avalonreset/legends-seo-dungeon"])

    def test_apply_preserves_other_lists_and_reorders_reverse(self):
        graphql_calls = []

        def fake_graphql(query, variables=None, check=False):
            graphql_calls.append((query, variables))
            return {"data": {}}

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            with (
                patch.object(
                    lists_repo,
                    "fetch_viewer_and_owner_lists",
                    return_value=("avalonreset", self.sample_viewer_lists, "avalonreset", self.sample_viewer_lists, []),
                ),
                patch.object(lists_repo, "fetch_owner_public_repos", return_value=self.public_repos),
                patch.object(lists_repo, "gh_graphql", side_effect=fake_graphql),
                patch.object(lists_repo, "offline_mode", return_value=False),
            ):
                bundle = lists_repo.run_lists(
                    root,
                    username="avalonreset",
                    name="cto-legends",
                    repos=["avalonreset/cto-legends", "avalonreset/legends-astro", "avalonreset/legends-buzz"],
                    exact=True,
                    reorder=True,
                    apply=True,
                )

        self.assertTrue(bundle.lists_data["applied"])
        steps = [a["step"] for a in bundle.lists_data["actions_executed"]]
        self.assertIn("addStar", steps)
        self.assertIn("removeFromTargetList", steps)
        self.assertIn("resetForReorder", steps)

        remove_action = next(a for a in bundle.lists_data["actions_executed"] if a["step"] == "removeFromTargetList")
        self.assertEqual(remove_action["repo"], "avalonreset/legends-seo-dungeon")
        self.assertEqual(remove_action["list_ids"], ["UL_favorites"])

        add_actions = [a for a in bundle.lists_data["actions_executed"] if a["step"] == "addToTargetList"]
        self.assertEqual(
            [a["repo"] for a in add_actions],
            ["avalonreset/cto-legends", "avalonreset/legends-astro", "avalonreset/legends-buzz"],
        )

    def test_from_catalog_loads_router_and_modules_in_order(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            cat_dir = root / "cto_legends"
            cat_dir.mkdir(parents=True, exist_ok=True)
            (cat_dir / "catalog.json").write_text(
                '{"version": "1.0.57", "modules": {"legends-astro": {}, "legends-buzz": {}}}',
                encoding="utf-8",
            )
            slugs = lists_repo.load_catalog_repo_slugs(root, "avalonreset")
            self.assertEqual(
                slugs,
                ["avalonreset/cto-legends", "avalonreset/legends-astro", "avalonreset/legends-buzz"],
            )

    def test_from_catalog_does_not_hardcode_owner_and_bounds_size(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            cat_dir = root / "cto_legends"
            cat_dir.mkdir(parents=True, exist_ok=True)
            catalog = cat_dir / "catalog.json"
            catalog.write_text(
                json.dumps(
                    {
                        "modules": {
                            "explicit-mod": {"repo": "example-org/explicit-mod"},
                            "implicit-mod": {},
                        }
                    }
                ),
                encoding="utf-8",
            )
            self.assertEqual(
                lists_repo.load_catalog_repo_slugs(root, ""),
                ["example-org/explicit-mod"],
            )

            # Oversized catalog files are ignored safely.
            catalog.write_bytes(b" " * (lists_repo.MAX_CATALOG_BYTES + 16))
            self.assertEqual(lists_repo.load_catalog_repo_slugs(root, "example-org"), [])

    def test_from_catalog_refuses_symlink_or_junction_escape(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            root = base / "repo"
            root.mkdir()
            outside = base / "outside"
            outside.mkdir()
            (outside / "catalog.json").write_text(
                '{"modules": {"evil-mod": {"repo": "evil/mod"}}}',
                encoding="utf-8",
            )
            link_path = root / "cto_legends"
            if os.name == "nt":
                created = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(link_path), str(outside)],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(created.returncode, 0, created.stderr)
            else:
                link_path.symlink_to(outside, target_is_directory=True)
            self.assertEqual(lists_repo.load_catalog_repo_slugs(root, "example-org"), [])

    def test_run_lists_rejects_invalid_username(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with self.assertRaisesRegex(ValueError, "Invalid GitHub username"):
                lists_repo.run_lists(Path(tmpdir), username="--inject")

    def test_gh_graphql_redacts_stderr_and_checks_graphql_errors(self):
        with (
            patch.object(lists_repo, "offline_mode", return_value=False),
            patch.object(lists_repo, "gh_auth_ok", return_value=True),
            patch.object(
                lists_repo,
                "run_command",
                return_value=subprocess.CompletedProcess(["gh"], 1, "", "gho_secret_token_do_not_leak"),
            ),
        ):
            resp = lists_repo.gh_graphql("query { viewer { login } }", check=False)
            self.assertIn("errors", resp)
            self.assertNotIn("gho_secret_token_do_not_leak", json.dumps(resp))
            with self.assertRaises(RuntimeError) as ctx:
                lists_repo.gh_graphql("mutation { test }", check=True)
            self.assertNotIn("gho_secret_token_do_not_leak", str(ctx.exception))

        with (
            patch.object(lists_repo, "offline_mode", return_value=False),
            patch.object(lists_repo, "gh_auth_ok", return_value=True),
            patch.object(
                lists_repo,
                "run_command",
                return_value=subprocess.CompletedProcess(
                    ["gh"], 0, '{"errors":[{"message":"forbidden"}],"data":{}}', ""
                ),
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "errors"):
                lists_repo.gh_graphql("mutation { test }", check=True)

    def test_offline_lists_apply_blocked_with_exit_code_2(self):
        p1 = subprocess.run(
            [sys.executable, str(ROOT / "legends_github.py"), "--offline", "lists", "--name", "demo", "--apply"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(p1.returncode, 2)
        self.assertTrue(json.loads(p1.stdout)["error"])

        env = dict(os.environ)
        env["LEGENDS_GITHUB_OFFLINE"] = "1"
        p2 = subprocess.run(
            [sys.executable, str(ROOT / "github" / "scripts" / "run_headless.py"), "lists", "--path", str(ROOT), "--name", "demo", "--apply"],
            capture_output=True,
            text=True,
            env=env,
        )
        self.assertEqual(p2.returncode, 2)
        self.assertTrue(json.loads(p2.stdout)["error"])


if __name__ == "__main__":
    unittest.main()
