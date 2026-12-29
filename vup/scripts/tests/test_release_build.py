"""Verify release builds and XBPS repository indexing."""
import contextlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'vup/scripts'))
import manage_release

workflow = (ROOT / '.github/workflows/build.yml').read_text()
block = workflow.split('      - name: Prepare Artifacts\n')[1]
PREPARE_SCRIPT = textwrap.dedent(block.split('        run: |\n')[1].split('\n      - name:')[0])


class ReleaseBuildTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'void-packages/srcpkgs').mkdir(parents=True)
        for name in ['alpha', 'beta']:
            pkg = self.root / 'vup/vup/srcpkgs/core' / name
            pkg.mkdir(parents=True)
            (pkg / 'template').write_text('archs="x86_64 aarch64"\n')
        bin_dir = self.root / 'bin'
        bin_dir.mkdir()
        compiler = bin_dir / 'vuru'
        compiler.write_text(textwrap.dedent('''\
            #!/bin/sh
            for pkg; do :; done
            echo "Build output for $pkg"
            [ "$pkg" != "$FAIL_PACKAGE" ]
        '''))
        compiler.chmod(0o755)
        self.env = {
            **os.environ, 'PATH': f'{bin_dir}:{os.environ["PATH"]}',
            'CATEGORY': 'core', 'ARCH': 'aarch64', 'PACKAGES': 'alpha beta',
            'FAIL_PACKAGE': '',
        }

    def build(self, **env):
        return subprocess.run(
            [sys.executable, str(ROOT / 'vup/scripts/build_runner.py')],
            cwd=self.root / 'void-packages', env={**self.env, **env},
            capture_output=True, text=True,
        )

    def report(self, category='core'):
        return json.loads((self.root / f'void-packages/report-{category}-aarch64.json').read_text())

    def test_successful_build_exits_zero(self):
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([r['status'] for r in self.report()['results']], ['success', 'success'])

    def test_failed_package_exits_nonzero_and_preserves_remaining_results(self):
        result = self.build(FAIL_PACKAGE='alpha')
        self.assertNotEqual(result.returncode, 0)
        report = self.report()
        self.assertEqual([r['status'] for r in report['results']], ['failure', 'success'])
        self.assertIn('Build output for alpha', report['results'][0]['error_log'])
        self.assertFalse((self.root / 'void-packages/srcpkgs/alpha').exists())

    def test_failed_build_logs_can_still_be_prepared_for_upload(self):
        self.assertNotEqual(self.build(FAIL_PACKAGE='alpha').returncode, 0)
        result = subprocess.run(
            ['bash', '-e', '-c', PREPARE_SCRIPT], cwd=self.root,
            env=self.env, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.root / 'logs-out/report-core-aarch64.json').exists())
        self.assertIn('Build output for alpha', (self.root / 'logs-out/alpha.log').read_text())

    def test_empty_build_cannot_pass(self):
        self.assertNotEqual(self.build(PACKAGES='deleted').returncode, 0)
        self.assertEqual(self.report()['results'], [])

    def test_unsupported_architecture_cannot_pass_without_building(self):
        for template in self.root.glob('vup/vup/srcpkgs/core/*/template'):
            template.write_text('archs="x86_64"\n')
        self.assertNotEqual(self.build().returncode, 0)
        self.assertEqual(self.report()['results'], [])

    def test_missing_category_still_writes_architecture_report(self):
        self.assertNotEqual(self.build(CATEGORY='missing').returncode, 0)
        self.assertEqual(self.report('missing'), {
            'category': 'missing', 'arch': 'aarch64', 'results': [],
        })


class ReleaseAssetTests(unittest.TestCase):
    repo = 'VUP-Linux/vup'
    tag = 'editors-x86_64-current'

    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(contextlib.chdir(tmp))

    def test_only_a_missing_release_can_start_empty(self):
        for status in ('403', '404', '500'):
            response = subprocess.CompletedProcess(['gh'], 1, json.dumps({'status': status}))
            with self.subTest(status=status), patch('subprocess.run', return_value=response):
                if status == '404':
                    manage_release.download_release(self.repo, self.tag)
                    self.assertEqual(json.loads(manage_release.SNAPSHOT.read_text()), [])
                else:
                    with self.assertRaises(subprocess.CalledProcessError):
                        manage_release.download_release(self.repo, self.tag)

    def test_incomplete_download_cannot_reach_cleanup(self):
        response = subprocess.CompletedProcess(['gh'], 0, json.dumps({
            'assets': [{'name': 'old.xbps', 'size': 5}],
        }))
        with patch('subprocess.run', side_effect=[response, None]):
            with self.assertRaisesRegex(RuntimeError, 'Incomplete release download'):
                manage_release.download_release(self.repo, self.tag)
        self.assertFalse(manage_release.SNAPSHOT.exists())

    def test_only_superseded_files_from_this_snapshot_are_deleted(self):
        dist = manage_release.DIST_DIR
        dist.mkdir()
        names = ['alpha-1.xbps', 'beta-1.xbps', 'x86_64-repodata']
        for name in names:
            (dist / name).write_bytes(b'old')
        response = subprocess.CompletedProcess(['gh'], 0, json.dumps({
            'assets': [{'name': name, 'size': 3} for name in names],
        }))
        with patch('subprocess.run', side_effect=[response, None]):
            manage_release.download_release(self.repo, self.tag)
        (dist / 'alpha-1.xbps').unlink()
        (dist / 'alpha-2.xbps').write_bytes(b'new')
        with patch('subprocess.run') as gh:
            manage_release.clean_remote_assets(self.repo, self.tag)
        gh.assert_called_once_with(
            ['gh', 'release', 'delete-asset', self.tag, 'alpha-1.xbps', '--repo', self.repo, '--yes'],
            check=True,
        )


@unittest.skipUnless(
    all(shutil.which(tool) for tool in ('xbps-create', 'xbps-query', 'xbps-rindex')),
    'XBPS tools are required',
)
class ReleaseIndexTests(unittest.TestCase):
    def test_index_honors_explicit_reverts(self):
        old = 'ruffle-2025.04.30_1'
        stable = 'ruffle-0.8.0_1'
        arch = 'x86_64'
        for reverts, expected in (([], old), (['--reverts', '2025.04.30_1'], stable)):
            with self.subTest(expected=expected), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                payload = root / 'payload'
                payload.mkdir()
                (payload / 'data').touch()
                dist = root / 'dist'
                dist.mkdir()
                for pkgver, options in ((old, []), (stable, reverts)):
                    subprocess.run(
                        ['xbps-create', '-q', '-A', arch, '-n', pkgver,
                         '-s', 'Release test package', *options, str(payload)],
                        cwd=dist, check=True,
                    )

                env = {**os.environ, 'XBPS_ARCH': arch}
                subprocess.run(
                    ['sh', str(ROOT / 'vup/scripts/index_release.sh'), str(dist)],
                    env=env, check=True,
                )
                indexed = subprocess.check_output(
                    ['xbps-query', '-i', '--repository', str(dist), '-p', 'pkgver', 'ruffle'],
                    env=env, text=True,
                ).strip()
                self.assertEqual(indexed, expected)
                self.assertEqual([path.name for path in dist.glob('*.xbps')],
                                 [f'{expected}.{arch}.xbps'])


if __name__ == '__main__':
    unittest.main()
