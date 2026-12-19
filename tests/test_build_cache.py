#!/usr/bin/env python3
"""Check variant isolation, clean reruns and shared download cache keys."""
from pathlib import Path
import os
import subprocess
import tempfile
import textwrap
import unittest

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = (ROOT / '.github/workflows/build-immortalwrt.yml').read_text()


def step_script(name, next_name):
    block = WORKFLOW.split(f'    - name: {name}\n', 1)[1].split(f'    - name: {next_name}\n', 1)[0]
    return textwrap.dedent(block.split('      run: |\n', 1)[1].split('\n    #', 1)[0])


class CacheTests(unittest.TestCase):
    def test_workflow_does_not_export_openwrt_package_variant(self):
        self.assertNotRegex(WORKFLOW, r'\bBUILD_VARIANT\b')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.tree = self.path / 'openwrt'
        self.tree.mkdir()
        for name in ('tools', 'toolchain', 'include', 'scripts', 'config', 'target/linux/x86'):
            directory = self.tree / name
            directory.mkdir(parents=True, exist_ok=True)
            (directory / 'Makefile').write_text(name + '\n')
        (self.tree / 'Config.in').write_text('config\n')
        (self.tree / 'rules.mk').write_text('rules\n')
        self.config = self.path / 'build.config'
        self.envfile = self.path / 'envfile'
        bin_dir = self.path / 'bin'
        bin_dir.mkdir()
        for name, contents in {'dpkg-query': 'printf "host-dependencies=1\\n"',
                               'date': 'printf "202652\\n"'}.items():
            executable = bin_dir / name
            executable.write_text('#!/bin/sh\n' + contents + '\n')
            executable.chmod(0o755)
        self.env = {**os.environ, 'PATH': str(bin_dir) + ':' + os.environ['PATH'],
                    'GITHUB_WORKSPACE': str(self.path), 'BUILD_CONFIG': self.config.name,
                    'TARGET_BOARD': 'x86', 'TARGET_ID': 'x86-64', 'GITHUB_ENV': str(self.envfile),
                    'GITHUB_RUN_ID': '99', 'GITHUB_RUN_ATTEMPT': '1'}
        self.script = step_script('Compute cache keys', 'Cache toolchain')

    def keys(self, variant, arch, nocache='false', attempt='1'):
        self.envfile.write_text('')
        self.config.write_text('CONFIG_TARGET_BOARD="x86"\nCONFIG_CCACHE=y\n'
                               f'CONFIG_TARGET_OPTIMIZATION="-O2 -pipe -march={arch}"\n')
        result = subprocess.run(['bash', '-e', '-o', 'pipefail'], input=self.script,
                                cwd=self.path, capture_output=True, text=True,
                                env={**self.env, 'FIRMWARE_VARIANT': variant, 'NOCACHE': nocache,
                                     'GITHUB_RUN_ATTEMPT': attempt})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return dict(line.split('=', 1) for line in self.envfile.read_text().splitlines())

    def test_two_variants_share_source_cache_but_not_compiler_caches(self):
        v2 = self.keys('goldmont-plus-x86-64', 'x86-64-v2')
        v4 = self.keys('tigerlake-x86-64', 'x86-64-v4')
        self.assertEqual(v2['DL_KEY'], v4['DL_KEY'])
        self.assertEqual(v2['DL_RESTORE'], v4['DL_RESTORE'])
        self.assertNotEqual(v2['TC_KEY'], v4['TC_KEY'])
        self.assertNotEqual(v2['CC_KEY'], v4['CC_KEY'])

    def test_no_cache_reruns_do_not_restore_previous_attempt(self):
        first = self.keys('goldmont-plus-x86-64', 'x86-64-v2', 'true', '1')
        rerun = self.keys('goldmont-plus-x86-64', 'x86-64-v2', 'true', '2')
        self.assertEqual(first['DL_RESTORE'], '')
        self.assertEqual(rerun['DL_RESTORE'], '')
        for key in ('TC_KEY', 'CC_KEY', 'DL_KEY'):
            self.assertNotEqual(first[key], rerun[key])

    def test_build_system_change_invalidates_toolchain_cache(self):
        before = self.keys('goldmont-plus-x86-64', 'x86-64-v2')
        (self.tree / 'include/Makefile').write_text('changed\n')
        after = self.keys('goldmont-plus-x86-64', 'x86-64-v2')
        self.assertNotEqual(before['TC_KEY'], after['TC_KEY'])
        self.assertEqual(before['DL_KEY'], after['DL_KEY'])

    def test_incomplete_toolchain_cache_is_removed(self):
        script = step_script('Skip toolchain rebuild', 'Load custom feeds')
        host = self.tree / 'staging_dir/host/bin'
        host.mkdir(parents=True)
        (host / 'autoconf').write_text('broken')
        toolchain = self.tree / 'staging_dir/toolchain-test/bin'
        toolchain.mkdir(parents=True)
        (toolchain / 'test-gcc').write_text('broken')
        output = self.path / 'output'
        result = subprocess.run(['bash', '-e', '-o', 'pipefail'], input=script, cwd=self.path,
                                env={**self.env, 'GITHUB_OUTPUT': str(output)}, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(host.exists())
        self.assertFalse(toolchain.exists())
        self.assertFalse(output.exists())

    def test_complete_toolchain_cache_can_skip_host_rebuild(self):
        script = step_script('Skip toolchain rebuild', 'Load custom feeds')
        host = self.tree / 'staging_dir/host/bin'
        host.mkdir(parents=True)
        autoconf = host / 'autoconf'
        autoconf.write_text('#!/bin/sh\n')
        autoconf.chmod(0o755)
        toolchain = self.tree / 'staging_dir/toolchain-test/bin'
        toolchain.mkdir(parents=True)
        compiler = toolchain / 'test-gcc'
        compiler.write_text('#!/bin/sh\n')
        compiler.chmod(0o755)
        (self.tree / 'Makefile').write_text('test: $(tools/stamp-compile) $(toolchain/stamp-install)\n')
        output = self.path / 'output'
        result = subprocess.run(['bash', '-e', '-o', 'pipefail'], input=script, cwd=self.path,
                                env={**self.env, 'GITHUB_OUTPUT': str(output)}, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('usable=true', output.read_text())
        self.assertTrue(compiler.exists())


if __name__ == '__main__':
    unittest.main()
