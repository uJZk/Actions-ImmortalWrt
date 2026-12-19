#!/usr/bin/env python3
"""Exercise fragment validation and safe replacement of kernel configs."""
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('kernel_merge', ROOT / 'scripts/merge-kernel-config.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

FAKE_TOOL = r'''#!/usr/bin/env python3
from pathlib import Path
import re, sys
assert sys.argv[1] == '+'
items = {}
for path in sys.argv[2:]:
    for line in Path(path).read_text().splitlines():
        m = re.fullmatch(r'(CONFIG_\w+)=(.+)', line)
        if m:
            items[m[1]] = m[2]
        else:
            m = re.fullmatch(r'# (CONFIG_\w+) is not set', line)
            if m: items[m[1]] = 'n'
for name, value in sorted(items.items()):
    print(f'# {name} is not set' if value == 'n' else f'{name}={value}')
'''


class KernelConfigMergeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.base = self.path / 'config-6.18'
        self.fragment = self.path / 'fragment'
        self.tool = self.path / 'kconfig.pl'
        self.tool.write_text(FAKE_TOOL)
        self.tool.chmod(0o755)
        self.base.write_text('CONFIG_BASE=y\nCONFIG_DISABLED=y\n# CONFIG_ENABLED is not set\n')
        self.fragment.write_text('# project changes\n# CONFIG_DISABLED is not set\nCONFIG_ENABLED=y\nCONFIG_NEW=42\n')

    def test_merge_preserves_base_and_applies_enabled_and_disabled_overrides(self):
        module.merge(self.tool, self.base, self.fragment)
        self.assertEqual(module.symbols(self.base.read_text()), {
            'CONFIG_BASE': 'y', 'CONFIG_DISABLED': 'n', 'CONFIG_ENABLED': 'y', 'CONFIG_NEW': '42'})

    def test_invalid_fragment_leaves_base_untouched(self):
        for text in ('CONFIG_A=y\nCONFIG_A=n\n', '# CONFIG_A is disabled\n', 'CONFIG_A\n', '# comments only\n'):
            with self.subTest(fragment=text):
                original = self.base.read_text()
                self.fragment.write_text(text)
                with self.assertRaises(ValueError):
                    module.merge(self.tool, self.base, self.fragment)
                self.assertEqual(self.base.read_text(), original)

    def test_bad_or_failed_merger_never_replaces_base(self):
        for tool_body, exception in (("#!/bin/sh\nprintf 'CONFIG_WRONG=y\\n'\n", ValueError),
                                     ('#!/bin/sh\nexit 1\n', subprocess.CalledProcessError),
                                     ("#!/bin/sh\necho warning >&2\nexit 0\n", ValueError)):
            with self.subTest(tool=tool_body):
                original = self.base.read_text()
                self.tool.write_text(tool_body)
                with self.assertRaises(exception):
                    module.merge(self.tool, self.base, self.fragment)
                self.assertEqual(self.base.read_text(), original)


if __name__ == '__main__':
    unittest.main()
