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
                import _winapi

                _winapi.CreateJunction(str(outside), str(link_path))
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

    def test_update_existing_private_list_description_preserves_privacy(self):
        private_lists = [
            {
                "id": "UL_private",
                "name": "my-private-list",
                "slug": "my-private-list",
                "description": "Old private notes",
                "is_private": True,
                "total_count": 0,
                "url": "https://github.com/stars/avalonreset/lists/my-private-list",
                "items": [],
            }
        ]
        updated_lists = [dict(private_lists[0], description="Updated notes")]
        graphql_calls = []

        def fake_graphql(query, variables=None, check=False):
            graphql_calls.append((query, variables))
            return {"data": {"updateUserList": {"list": {"id": "UL_private", "isPrivate": True}}}}

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            with (
                patch.object(
                    lists_repo,
                    "fetch_viewer_and_owner_lists",
                    return_value=("avalonreset", private_lists, "avalonreset", private_lists, []),
                ),
                patch.object(lists_repo, "offline_mode", return_value=False),
            ):
                plan_bundle = lists_repo.run_lists(
                    root,
                    username="avalonreset",
                    name="my-private-list",
                    description="Updated notes",
                    private=False,
                    apply=False,
                )
            self.assertEqual(plan_bundle.lists_data["planned_mutations"][0]["step"], "updateUserList")
            self.assertTrue(plan_bundle.lists_data["planned_mutations"][0]["is_private"])
            self.assertTrue(plan_bundle.lists_data["target_list"]["is_private"])

            with (
                patch.object(
                    lists_repo,
                    "fetch_viewer_and_owner_lists",
                    side_effect=[
                        ("avalonreset", private_lists, "avalonreset", private_lists, []),
                        ("avalonreset", updated_lists, "avalonreset", updated_lists, []),
                    ],
                ),
                patch.object(lists_repo, "gh_graphql", side_effect=fake_graphql),
                patch.object(lists_repo, "offline_mode", return_value=False),
            ):
                apply_bundle = lists_repo.run_lists(
                    root,
                    username="avalonreset",
                    name="my-private-list",
                    description="Updated notes",
                    private=False,
                    apply=True,
                )
        self.assertTrue(apply_bundle.lists_data["applied"])
        self.assertEqual(len(graphql_calls), 1)
        self.assertTrue(graphql_calls[0][1]["isPrivate"])
        self.assertTrue(apply_bundle.lists_data["target_list"]["is_private"])

        # Plan mode making an existing public list private also reflects effective_private=True.
        with tempfile.TemporaryDirectory() as tmpdir:
            with (
                patch.object(
                    lists_repo,
                    "fetch_viewer_and_owner_lists",
                    return_value=("avalonreset", self.sample_viewer_lists, "avalonreset", self.sample_viewer_lists, []),
                ),
                patch.object(lists_repo, "offline_mode", return_value=False),
            ):
                make_priv_plan = lists_repo.run_lists(
                    Path(tmpdir),
                    username="avalonreset",
                    name="cto-legends",
                    private=True,
                    apply=False,
                )
        self.assertTrue(make_priv_plan.lists_data["planned_mutations"][0]["is_private"])
        self.assertTrue(make_priv_plan.lists_data["target_list"]["is_private"])

    def test_fetch_lists_paginates_over_100_items(self):
        page1_nodes = [
            {
                "id": f"R_{idx:03d}",
                "name": f"repo-{idx:03d}",
                "nameWithOwner": f"avalonreset/repo-{idx:03d}",
                "description": "",
                "url": f"https://github.com/avalonreset/repo-{idx:03d}",
                "stargazerCount": idx,
                "viewerHasStarred": True,
            }
            for idx in range(1, 101)
        ]
        page2_nodes = [
            {
                "id": f"R_{idx:03d}",
                "name": f"repo-{idx:03d}",
                "nameWithOwner": f"avalonreset/repo-{idx:03d}",
                "description": "",
                "url": f"https://github.com/avalonreset/repo-{idx:03d}",
                "stargazerCount": idx,
                "viewerHasStarred": True,
            }
            for idx in range(101, 126)
        ]
        responses = [
            {
                "data": {
                    "viewer": {
                        "login": "avalonreset",
                        "lists": {
                            "totalCount": 1,
                            "pageInfo": {"hasNextPage": False, "endCursor": "L1"},
                            "nodes": [
                                {
                                    "id": "UL_big_list",
                                    "name": "big-list",
                                    "slug": "big-list",
                                    "description": "Over 100 repos",
                                    "isPrivate": False,
                                    "items": {
                                        "totalCount": 125,
                                        "pageInfo": {"hasNextPage": True, "endCursor": "CUR_100"},
                                        "nodes": page1_nodes,
                                    },
                                }
                            ],
                        },
                    }
                }
            },
            {
                "data": {
                    "node": {
                        "id": "UL_big_list",
                        "items": {
                            "totalCount": 125,
                            "pageInfo": {"hasNextPage": False, "endCursor": "CUR_125"},
                            "nodes": page2_nodes,
                        },
                    }
                }
            },
        ]
        calls = []

        def fake_graphql(query, variables=None, check=False):
            calls.append((query, variables))
            return responses[len(calls) - 1]

        with (
            patch.object(lists_repo, "offline_mode", return_value=False),
            patch.object(lists_repo, "gh_auth_ok", return_value=True),
            patch.object(lists_repo, "gh_graphql", side_effect=fake_graphql),
        ):
            viewer, viewer_lists, owner, owner_lists, warnings = lists_repo.fetch_viewer_and_owner_lists(strict=True)

        self.assertEqual(viewer, "avalonreset")
        self.assertEqual(owner, "avalonreset")
        self.assertEqual(warnings, [])
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][1], {"listId": "UL_big_list", "endCursor": "CUR_100"})
        self.assertEqual(len(viewer_lists[0]["items"]), 125)
        self.assertFalse(viewer_lists[0]["has_next_page"])
        self.assertFalse(viewer_lists[0]["truncated"])
        self.assertFalse(lists_repo.is_list_truncated(viewer_lists[0]))
        membership = lists_repo.build_existing_membership_map(viewer_lists)
        self.assertEqual(membership["avalonreset/repo-125"], ["UL_big_list"])

    def test_apply_refuses_truncated_viewer_list_fail_closed(self):
        truncated_lists = [
            {
                "id": "UL_huge",
                "name": "huge-list",
                "slug": "huge-list",
                "description": "",
                "is_private": False,
                "total_count": 250,
                "has_next_page": True,
                "truncated": True,
                "url": "https://github.com/stars/avalonreset/lists/huge-list",
                "items": self.sample_viewer_lists[0]["items"],
            }
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            with (
                patch.object(
                    lists_repo,
                    "fetch_viewer_and_owner_lists",
                    return_value=("avalonreset", truncated_lists, "avalonreset", truncated_lists, []),
                ),
                patch.object(lists_repo, "fetch_owner_public_repos", return_value=self.public_repos),
                patch.object(lists_repo, "gh_graphql") as mock_gql,
                patch.object(lists_repo, "offline_mode", return_value=False),
            ):
                plan_bundle = lists_repo.run_lists(
                    root,
                    username="avalonreset",
                    name="cto-legends",
                    repos=["avalonreset/cto-legends"],
                    apply=False,
                )
                self.assertTrue(plan_bundle.lists_data["blocked"])
                with self.assertRaisesRegex(RuntimeError, "truncated"):
                    lists_repo.run_lists(
                        root,
                        username="avalonreset",
                        name="cto-legends",
                        repos=["avalonreset/cto-legends"],
                        apply=True,
                    )
                mock_gql.assert_not_called()

    def test_graphql_read_errors_and_missing_user_fail_closed(self):
        # Partial viewer response with GraphQL errors must warn in plan mode and raise in apply mode.
        partial_err_resp = {
            "errors": [{"message": "gho_secret_graphql_error_do_not_leak"}],
            "data": {"viewer": {"login": "avalonreset", "lists": {"totalCount": 0, "nodes": []}}},
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            with (
                patch.object(lists_repo, "offline_mode", return_value=False),
                patch.object(lists_repo, "gh_auth_ok", return_value=True),
                patch.object(lists_repo, "gh_graphql", return_value=partial_err_resp) as mock_gql,
            ):
                plan_bundle = lists_repo.run_lists(root, name="cto-legends", apply=False)
                self.assertTrue(plan_bundle.lists_data["warnings"])
                self.assertNotIn("gho_secret_graphql_error_do_not_leak", json.dumps(plan_bundle.lists_data))
                self.assertTrue(plan_bundle.lists_data["blocked"])
                with self.assertRaises(RuntimeError) as ctx:
                    lists_repo.run_lists(root, name="cto-legends", apply=True)
                self.assertNotIn("gho_secret_graphql_error_do_not_leak", str(ctx.exception))
                # Only the initial read query ran; no mutation was executed.
                for call in mock_gql.call_args_list:
                    self.assertNotIn("mutation", call.args[0])

        # Missing target user (data.user is None) warns in plan mode and raises in apply mode.
        viewer_ok = {
            "data": {
                "viewer": {
                    "login": "avalonreset",
                    "lists": {"totalCount": 0, "pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []},
                }
            }
        }
        missing_user_resp = {"data": {"user": None}}
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            with (
                patch.object(lists_repo, "offline_mode", return_value=False),
                patch.object(lists_repo, "gh_auth_ok", return_value=True),
                patch.object(lists_repo, "gh_graphql", side_effect=[viewer_ok, missing_user_resp]),
            ):
                plan_bundle = lists_repo.run_lists(root, username="ghost-user", apply=False)
                self.assertTrue(any("ghost-user" in w for w in plan_bundle.lists_data["warnings"]))
            with (
                patch.object(lists_repo, "offline_mode", return_value=False),
                patch.object(lists_repo, "gh_auth_ok", return_value=True),
                patch.object(lists_repo, "gh_graphql", side_effect=[viewer_ok, missing_user_resp]),
            ):
                with self.assertRaisesRegex(RuntimeError, "ghost-user"):
                    lists_repo.run_lists(root, username="ghost-user", name="demo", apply=True)

    def test_gh_graphql_uses_hostname_stdin_json_validates_vars_and_preserves_empty_lists(self):
        for bad_key in ("query", "operationName", "--hostname", "bad-key", "1invalid", ""):
            with self.subTest(bad_key=bad_key), self.assertRaisesRegex(ValueError, "Invalid GraphQL variable name"):
                lists_repo.gh_graphql("query { viewer { login } }", variables={bad_key: "x"})

        with (
            patch.object(lists_repo, "offline_mode", return_value=False),
            patch.object(lists_repo, "gh_auth_ok", return_value=True),
            patch.object(
                lists_repo,
                "run_command",
                return_value=subprocess.CompletedProcess(["gh"], 0, '{"data":{"ok":true}}', ""),
            ) as mock_run,
        ):
            payload = lists_repo.gh_graphql(
                "mutation($listIds: [ID!]!, $isPrivate: Boolean!) { test }",
                variables={"listIds": [], "isPrivate": True, "optional": None},
                check=True,
            )
        self.assertEqual(payload, {"data": {"ok": True}})
        cmd = mock_run.call_args.args[0]
        self.assertEqual(cmd, ["gh", "api", "graphql", "--hostname", "github.com", "--input", "-"])
        sent_body = json.loads(mock_run.call_args.kwargs["input"])
        self.assertEqual(sent_body["variables"], {"listIds": [], "isPrivate": True})

    def test_gh_repo_list_and_view_pass_double_dash_separator(self):
        with (
            patch.object(lists_repo, "offline_mode", return_value=False),
            patch.object(lists_repo, "gh_auth_ok", return_value=True),
            patch.object(
                lists_repo,
                "run_command",
                return_value=subprocess.CompletedProcess(["gh"], 0, "[]", ""),
            ) as mock_list,
        ):
            lists_repo.fetch_owner_public_repos("avalonreset")
        list_cmd = mock_list.call_args.args[0]
        self.assertEqual(list_cmd[-2:], ["--", "avalonreset"])

        with (
            patch.object(lists_repo, "offline_mode", return_value=False),
            patch.object(lists_repo, "gh_auth_ok", return_value=True),
            patch.object(
                lists_repo,
                "run_command",
                return_value=subprocess.CompletedProcess(["gh"], 0, "{}", ""),
            ) as mock_view,
        ):
            lists_repo.fetch_single_repo_node("avalonreset/legends-github")
        view_cmd = mock_view.call_args.args[0]
        self.assertEqual(view_cmd[-2:], ["--", "avalonreset/legends-github"])

    def test_item_pagination_respects_page_cap_and_fails_closed_in_apply(self):
        call_count = 0

        def fake_graphql(query, variables=None, check=False):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return {
                    "data": {
                        "viewer": {
                            "login": "avalonreset",
                            "lists": {
                                "totalCount": 1,
                                "pageInfo": {"hasNextPage": False, "endCursor": "L1"},
                                "nodes": [
                                    {
                                        "id": "UL_endless",
                                        "name": "endless",
                                        "slug": "endless",
                                        "description": "",
                                        "isPrivate": False,
                                        "items": {
                                            "totalCount": 9999,
                                            "pageInfo": {"hasNextPage": True, "endCursor": "C_1"},
                                            "nodes": [
                                                {
                                                    "id": "R_1",
                                                    "name": "repo-1",
                                                    "nameWithOwner": "avalonreset/repo-1",
                                                    "description": "",
                                                    "url": "https://github.com/avalonreset/repo-1",
                                                    "stargazerCount": 1,
                                                    "viewerHasStarred": True,
                                                }
                                            ],
                                        },
                                    }
                                ],
                            },
                        }
                    }
                }
            return {
                "data": {
                    "node": {
                        "id": "UL_endless",
                        "items": {
                            "totalCount": 9999,
                            "pageInfo": {"hasNextPage": True, "endCursor": f"C_{call_count}"},
                            "nodes": [
                                {
                                    "id": f"R_{call_count}",
                                    "name": f"repo-{call_count}",
                                    "nameWithOwner": f"avalonreset/repo-{call_count}",
                                    "description": "",
                                    "url": f"https://github.com/avalonreset/repo-{call_count}",
                                    "stargazerCount": 1,
                                    "viewerHasStarred": True,
                                }
                            ],
                        },
                    }
                }
            }

        with (
            patch.object(lists_repo, "offline_mode", return_value=False),
            patch.object(lists_repo, "gh_auth_ok", return_value=True),
            patch.object(lists_repo, "gh_graphql", side_effect=fake_graphql),
        ):
            _, viewer_lists, _, _, warnings = lists_repo.fetch_viewer_and_owner_lists(strict=False)
            self.assertEqual(call_count, lists_repo.MAX_ITEM_PAGES)
            self.assertTrue(viewer_lists[0]["truncated"])
            self.assertTrue(any("truncated" in w for w in warnings))

        call_count = 0
        with tempfile.TemporaryDirectory() as tmpdir:
            with (
                patch.object(lists_repo, "offline_mode", return_value=False),
                patch.object(lists_repo, "gh_auth_ok", return_value=True),
                patch.object(lists_repo, "gh_graphql", side_effect=fake_graphql),
            ):
                with self.assertRaisesRegex(RuntimeError, "truncated"):
                    lists_repo.run_lists(Path(tmpdir), name="endless", apply=True)
            self.assertEqual(call_count, lists_repo.MAX_ITEM_PAGES)


if __name__ == "__main__":
    unittest.main()
