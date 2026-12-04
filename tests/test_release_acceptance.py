"""Regressions for the concrete blockers found in the GeoGrid review."""
import json
import subprocess
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'github/scripts'))
import community_repo
import empire_repo
import legal_repo
import meta_repo
import release_repo


class ReleaseAcceptanceTests(unittest.TestCase):
    def test_ci_follows_nested_package_scripts_without_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workflow = root / 'ci.yml'
            workflow.write_text('run: pnpm check')
            (root / 'package.json').write_text(json.dumps({'scripts': {
                'check': 'pnpm run proof', 'proof': 'node --test && pnpm check'}}))
            self.assertEqual(community_repo.quality_ci([workflow], root),
                             ('good', 'Keep the current CI workflow.'))
            workflow.write_text('run: ./custom-validation.sh')
            self.assertIn('manual coverage review', community_repo.quality_ci([workflow], root)[1])

    def test_ordinary_extends_is_not_provenance(self):
        self.assertEqual(legal_repo.detect_upstream_signals('Visibility extends across the map.', ''), [])
        self.assertTrue(legal_repo.detect_upstream_signals('This is a fork of upstream.', ''))

    def test_changelog_accepts_bare_and_bracketed_versions(self):
        for heading in ('## 0.3.0 - 2026-09-20', '## [0.3.0] - 2026-09-20'):
            self.assertEqual(release_repo.changelog_versions(heading)[0]['version'], '0.3.0')

    def test_unavailable_metadata_cannot_authorize_remote_edits(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            snapshot = dict(repo='owner/project', repo_root=str(root), repo_name='project',
                            repo_type='Application', metadata={}, cached_context={},
                            seo_data={'recommended_description': 'A useful application'},
                            languages={}, social_preview_asset=None, primary_language='')
            with patch.object(meta_repo, 'build_snapshot', return_value=snapshot):
                payload = meta_repo.build_meta_payload(root)
            self.assertEqual(payload['current']['availability'], 'unavailable')
            self.assertFalse(any(c['status'] == 'ready' for c in payload['commands']))
            with patch.object(meta_repo, 'run_command') as execute:
                with self.assertRaisesRegex(RuntimeError, 'metadata unavailable'):
                    meta_repo.apply_meta_plan(payload)
                execute.assert_not_called()

    def test_no_per_host_installers_router_native(self):
        for name in ('social-preview-sop.md', 'legends-readme-style.md'):
            self.assertTrue((ROOT / 'github/references' / name).is_file())
        self.assertTrue((ROOT / 'github/scripts/render_social_preview.py').is_file())
        self.assertTrue((ROOT / 'scripts/render_social_preview.py').is_file())
        self.assertTrue((ROOT / 'scripts/render_banner.py').is_file())
        self.assertTrue((ROOT / 'scripts/run_headless.py').is_file())
        for installer in ('install.ps1', 'install.sh',
                          'install-codex.ps1', 'install-codex.sh'):
            self.assertFalse((ROOT / installer).exists())

    def test_empire_topic_sync_caps_at_20_and_skips_full_repos(self):
        def make_repo(name, topics, score=90):
            return {
                'name': name,
                'repo': f'owner/{name}',
                'topics': list(topics),
                'topics_count': len(topics),
                'stars': 10,
                'score': score,
            }

        repos = [
            make_repo('core-a', ['core-one', 'core-two', 'core-three'], score=95),
            make_repo('core-b', ['core-one', 'core-two', 'core-three'], score=94),
            make_repo('already-full', [f'topic-{i}' for i in range(1, 21)], score=92),
            make_repo('almost-full', [f'slot-{i}' for i in range(1, 20)], score=91),
        ]
        commands = empire_repo.repo_topic_sync_commands('owner', repos)
        by_repo = {cmd['command'].split('repos/owner/')[1].split('/topics')[0]: cmd['command'] for cmd in commands}

        self.assertNotIn('already-full', by_repo)
        self.assertNotIn('core-a', by_repo)
        self.assertNotIn('core-b', by_repo)
        self.assertIn('almost-full', by_repo)
        self.assertEqual(by_repo['almost-full'].count('-f names[]='), 20)
        self.assertIn('"core-one"', by_repo['almost-full'])

    def test_release_snapshot_diffs_from_latest_git_tag_not_untagged_changelog(self):
        def git(cwd, *args):
            proc = subprocess.run(['git', *args], cwd=cwd, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            git(root, 'init')
            git(root, 'config', 'user.name', 'Test Maintainer')
            git(root, 'config', 'user.email', 'maintainer@example.invalid')
            (root / 'README.md').write_text('# Demo\n', encoding='utf-8')
            (root / 'CHANGELOG.md').write_text('## [0.2.6] - 2026-11-22\n\n- Initial\n', encoding='utf-8')
            git(root, 'add', '.')
            git(root, 'commit', '-m', 'chore: release v0.2.6')
            git(root, 'tag', 'v0.2.6')

            # Simulate pre-tag release commit that bumps CHANGELOG to 0.3.0 before v0.3.0 tag exists.
            (root / 'CHANGELOG.md').write_text(
                '## [0.3.0] - 2026-12-03\n\n- Add gh CLI security checks\n\n## [0.2.6] - 2026-11-22\n\n- Initial\n',
                encoding='utf-8',
            )
            git(root, 'add', 'CHANGELOG.md')
            git(root, 'commit', '-m', 'feat: add gh CLI security checks')

            fake_releases = [{'tag': 'v0.2.6', 'title': 'v0.2.6', 'type': 'Latest', 'published': '2026-11-22T00:00:00Z'}]
            with (
                patch.object(release_repo, 'read_repo_cache', return_value=None),
                patch.object(release_repo, 'repo_slug_from_git', return_value='owner/demo'),
                patch.object(release_repo, 'gh_release_rows', return_value=fake_releases),
                patch.object(release_repo, 'gh_auth_ok', return_value=False),
            ):
                snapshot = release_repo.build_snapshot(root)
                payload = release_repo.build_release_payload(root)

        self.assertEqual(snapshot['latest_tag'], 'v0.2.6')
        self.assertEqual(snapshot['latest_changelog_version'], '0.3.0')
        self.assertEqual(snapshot['commits_since_release'], 1)
        self.assertEqual(len(snapshot['commits']), 1)
        self.assertIn('add gh CLI security checks', snapshot['commits'][0]['subject'])
        self.assertEqual(payload['commits_since_release'], 1)
        self.assertEqual(payload['release_verdict'], 'catch_up')
        self.assertIn('Add gh CLI security checks', payload['release_notes'])

    def test_empire_ecosystem_list_command_selects_name_and_explicit_repos(self):
        sample_repos = [
            {'name': 'cto-legends', 'repo': 'avalonreset/cto-legends', 'is_archived': False, 'visibility': 'public'},
            {'name': 'legends-github', 'repo': 'avalonreset/legends-github', 'is_archived': False, 'visibility': 'public'},
            {'name': 'old-archive', 'repo': 'avalonreset/old-archive', 'is_archived': True, 'visibility': 'public'},
            {'name': 'secret-repo', 'repo': 'avalonreset/secret-repo', 'is_archived': False, 'visibility': 'private'},
            {'name': 'local-only', 'repo': 'local-only', 'is_archived': False, 'visibility': 'public'},
        ]

        # 1. Router checkout with cto_legends/catalog.json -> cto-legends + --from-catalog.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'cto_legends').mkdir()
            (root / 'cto_legends' / 'catalog.json').write_text('{"modules": {}}', encoding='utf-8')
            cmd = empire_repo.ecosystem_list_command(root, 'avalonreset', sample_repos)
            self.assertEqual(
                cmd,
                'python legends_github.py lists --username avalonreset --name="cto-legends" --from-catalog --apply',
            )

        # 2. Module checkout with .legends-module -> cto-legends + explicit non-archived public --repo flags.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / '.legends-module').write_text('legends-github\n', encoding='utf-8')
            cmd = empire_repo.ecosystem_list_command(root, 'avalonreset', sample_repos)
            self.assertEqual(
                cmd,
                'python legends_github.py lists --username avalonreset --name="cto-legends" '
                '--repo avalonreset/cto-legends --repo avalonreset/legends-github --apply',
            )

        # 3. Generic checkout -> <owner>-ecosystem + explicit --repo flags.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            generic_repos = [
                {'name': 'alpha', 'repo': 'octocat/alpha', 'is_archived': False},
                {'name': 'beta', 'repo': 'octocat/beta', 'is_archived': False},
            ]
            cmd = empire_repo.ecosystem_list_command(root, 'octocat', generic_repos)
            self.assertEqual(
                cmd,
                'python legends_github.py lists --username octocat --name="octocat-ecosystem" '
                '--repo octocat/alpha --repo octocat/beta --apply',
            )

        # 4. End-to-end build_empire_payload emits explicit selectors and never uses module name.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'README.md').write_text('# legends-github\n', encoding='utf-8')
            (root / '.legends-module').write_text('legends-github\n', encoding='utf-8')
            remote_rows = [
                {
                    'name': 'cto-legends',
                    'nameWithOwner': 'avalonreset/cto-legends',
                    'description': 'Router',
                    'repositoryTopics': [],
                    'stargazerCount': 10,
                    'forkCount': 1,
                    'primaryLanguage': {'name': 'Python'},
                    'updatedAt': '2026-12-03T00:00:00Z',
                    'licenseInfo': {'spdxId': 'MIT'},
                    'homepageUrl': '',
                    'isArchived': False,
                    'url': 'https://github.com/avalonreset/cto-legends',
                },
                {
                    'name': 'legends-github',
                    'nameWithOwner': 'avalonreset/legends-github',
                    'description': 'GitHub engine',
                    'repositoryTopics': [],
                    'stargazerCount': 5,
                    'forkCount': 0,
                    'primaryLanguage': {'name': 'Python'},
                    'updatedAt': '2026-12-03T00:00:00Z',
                    'licenseInfo': {'spdxId': 'MIT'},
                    'homepageUrl': '',
                    'isArchived': False,
                    'url': 'https://github.com/avalonreset/legends-github',
                },
            ]
            with (
                patch.object(empire_repo, 'read_repo_cache', return_value=None),
                patch.object(empire_repo, 'repo_slug_from_git', return_value='avalonreset/legends-github'),
                patch.object(empire_repo, 'gh_repo_view', return_value={'name': 'legends-github', 'visibility': 'PUBLIC'}),
                patch.object(empire_repo, 'gh_repo_list', return_value=remote_rows),
                patch.object(empire_repo, 'gh_user_profile', return_value={'bio': 'Builder'}),
                patch.object(empire_repo, 'current_login', return_value='avalonreset'),
                patch.object(empire_repo, 'gh_auth_ok', return_value=True),
            ):
                payload, _ = empire_repo.build_empire_payload(root, 'avalonreset')
            list_entries = [c for c in payload['commands'] if c['label'] == 'Sync ecosystem GitHub Star List']
            self.assertEqual(len(list_entries), 1)
            self.assertEqual(list_entries[0]['status'], 'ready')
            self.assertIn('--name="cto-legends"', list_entries[0]['command'])
            self.assertIn('--repo avalonreset/cto-legends', list_entries[0]['command'])
            self.assertIn('--repo avalonreset/legends-github', list_entries[0]['command'])
            self.assertNotIn('--name "legends-github"', list_entries[0]['command'])

    def test_evergreen_svg_cards_and_single_codeowners(self):
        import xml.etree.ElementTree as ET

        render_src = (ROOT / 'scripts' / 'render_cards.py').read_text(encoding='utf-8')
        for stale in ('13 workflows', '13 clean-tree', '13-workflow'):
            self.assertNotIn(stale, render_src)
        for svg_path in sorted((ROOT / 'assets' / 'cards' / 'r1').glob('*.svg')):
            raw = svg_path.read_bytes()
            self.assertNotIn(b'\r', raw, svg_path.name)
            ET.fromstring(raw.decode('utf-8'))
        self.assertFalse((ROOT / 'CODEOWNERS').exists())
        self.assertTrue((ROOT / '.github' / 'CODEOWNERS').is_file())
