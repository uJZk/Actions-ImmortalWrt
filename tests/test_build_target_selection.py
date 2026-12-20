#!/usr/bin/env python3
"""Test dispatch target selection and release/cache decisions offline."""
from pathlib import Path
import json
import os
import subprocess
import tempfile
import textwrap
import unittest

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = (ROOT / '.github/workflows/build-immortalwrt.yml').read_text()
STEP = WORKFLOW.split('    - name: Resolve one source revision for both variants\n', 1)[1].split('\n  build:\n', 1)[0]
SCRIPT = textwrap.dedent(STEP.split('      run: |\n', 1)[1])
V2 = {'variant': 'goldmont-plus-x86-64', 'artifact_prefix': 'ImmortalWrt_goldmont-plus-x86-64'}
V4 = {'variant': 'tigerlake-x86-64', 'artifact_prefix': 'ImmortalWrt_tigerlake-x86-64'}


class TargetSelectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.output = self.path / 'output'
        self.marker = self.path / 'git-called'
        git = self.path / 'git'
        git.write_text('#!/bin/sh\nprintf called > "$GIT_MARKER"\nprintf "%s\\trefs/heads/master\\n" 1234567890123456789012345678901234567890\n')
        git.chmod(0o755)
        self.env = {**os.environ, 'PATH': str(self.path) + ':' + os.environ['PATH'],
                    'GITHUB_OUTPUT': str(self.output), 'GITHUB_SHA': 'abcdef1234567890',
                    'GIT_MARKER': str(self.marker)}
        for name in list(self.env):
            if name.startswith(('INPUT_', 'PAYLOAD_', 'RETRY_', 'NESTED_')):
                self.env.pop(name)

    def run_selection(self, **values):
        self.output.write_text('')
        self.marker.unlink(missing_ok=True)
        result = subprocess.run(['bash', '-e', '-o', 'pipefail'], input=SCRIPT, env={**self.env, **values},
                                text=True, capture_output=True)
        outputs = dict(line.split('=', 1) for line in self.output.read_text().splitlines())
        return result, outputs

    def test_defaults_select_both(self):
        result, out = self.run_selection()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(out['matrix'])['include'], [V2, V4])
        self.assertEqual(out['cache_writer'], V2['variant'])
        self.assertEqual(out['publish'], 'true')

    def test_independent_target_switches_and_cache_writer(self):
        for v2, v4, expected in [('true', 'false', V2), ('false', 'true', V4)]:
            with self.subTest(v2=v2, v4=v4):
                result, out = self.run_selection(INPUT_GOLDMONT_PLUS=v2, INPUT_TIGERLAKE=v4, INPUT_RELEASE='false')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(out['matrix'])['include'], [expected])
                self.assertEqual(out['cache_writer'], expected['variant'])

    def test_release_requires_both_and_rejects_empty_selection_before_network(self):
        for values in ({'INPUT_GOLDMONT_PLUS': 'false', 'INPUT_TIGERLAKE': 'false'},
                       {'INPUT_GOLDMONT_PLUS': 'true', 'INPUT_TIGERLAKE': 'false', 'INPUT_RELEASE': 'true'},
                       {'INPUT_GOLDMONT_PLUS': 'false', 'INPUT_TIGERLAKE': 'true', 'INPUT_RELEASE': 'true'},
                       {'INPUT_GOLDMONT_PLUS': 'invalid'}):
            with self.subTest(values=values):
                result, _ = self.run_selection(**values)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.marker.exists())
        result, out = self.run_selection(INPUT_RELEASE='true')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(out['publish'], 'true')
        self.assertEqual(json.loads(out['matrix'])['include'], [V2, V4])

    def test_flat_and_nested_dispatch_false_override_defaults(self):
        result, out = self.run_selection(INPUT_RELEASE='true', PAYLOAD_RELEASE='false')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(out['publish'], 'false')
        result, out = self.run_selection(INPUT_GOLDMONT_PLUS='true', NESTED_GOLDMONT_PLUS='true',
                                         PAYLOAD_GOLDMONT_PLUS='false', PAYLOAD_TIGERLAKE='true', INPUT_RELEASE='false')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(out['matrix'])['include'], [V4])
        result, out = self.run_selection(INPUT_TIGERLAKE='true', NESTED_TIGERLAKE='false', INPUT_RELEASE='false')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(out['matrix'])['include'], [V2])


if __name__ == '__main__':
    unittest.main()
