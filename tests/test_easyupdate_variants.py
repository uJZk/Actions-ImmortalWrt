#!/usr/bin/env python3
"""Exercise variant selection without contacting GitHub or invoking sysupgrade."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / 'files/usr/bin/easyupdate.sh'


class VariantSelectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.release = Path(self.tmp.name) / 'openwrt_release'
        source = SCRIPT.read_text().split('\nrotateLog\n\nif [ -z "$1" ]', 1)[0]
        source = source.replace('/etc/openwrt_release', str(self.release))
        source = source.replace("readonly LOG_MAIN='/tmp/easyupdatemain.log'",
                                f"readonly LOG_MAIN='{self.tmp.name}/easyupdate.log'")
        self.library = Path(self.tmp.name) / 'library.sh'
        self.library.write_text(source + '\n')

    def run_bash(self, command):
        return subprocess.run(['bash', '-c', 'source "$LIBRARY"\n' + command],
                              env={**os.environ, 'LIBRARY': str(self.library)},
                              text=True, capture_output=True)

    def test_only_exact_unique_variant_url_is_accepted(self):
        url = 'https://example/releases/immortalwrt-goldmont-plus-x86-64-combined-efi.img.gz'
        other = 'https://example/releases/immortalwrt-tigerlake-x86-64-combined-efi.img.gz'
        command = ('printf "%s\\n" "$URL1" "$URL2" | '
                   'selectFirmwareUrl immortalwrt-goldmont-plus-x86-64-combined-efi.img.gz')
        env = {**os.environ, 'LIBRARY': str(self.library), 'URL1': other, 'URL2': url}
        result = subprocess.run(['bash', '-c', 'source "$LIBRARY"\n' + command],
                                env=env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), url)
        for urls in ((other, other), (url, url), (url + '.sig', other)):
            result = subprocess.run(['bash', '-c', 'source "$LIBRARY"\n' + command],
                                    env={**env, 'URL1': urls[0], 'URL2': urls[1]},
                                    text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0)

    def test_variant_required_and_must_be_known(self):
        for value in ('', 'intel-x86-64-v3', 'amd-x86-64-v4', 'goldmont-plus-x86-64\nDISTRIB_VARIANT=bad'):
            self.release.write_text(f"DISTRIB_VARIANT='{value}'\n" if value else '')
            self.assertNotEqual(self.run_bash('getVariant').returncode, 0)
        for value in ('goldmont-plus-x86-64', 'tigerlake-x86-64'):
            self.release.write_text(f"DISTRIB_VARIANT='{value}'\n")
            result = self.run_bash('getVariant')
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout.strip(), value)

    def test_flash_rejects_other_variant_before_file_or_sysupgrade(self):
        self.release.write_text("DISTRIB_VARIANT='goldmont-plus-x86-64'\n")
        result = self.run_bash('sysupgrade() { exit 42; }; file=immortalwrt-tigerlake-x86-64-combined-efi.img.gz; flashFirmware')
        self.assertEqual(result.returncode, 1)
        self.assertIn('variant', result.stdout)


if __name__ == '__main__':
    unittest.main()
