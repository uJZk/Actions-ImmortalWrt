#!/usr/bin/env python3
"""Exercise variant selection without contacting GitHub or invoking sysupgrade."""
from pathlib import Path
import hashlib
import json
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
        source = source.replace('/tmp', self.tmp.name)
        source = source.replace('/etc/openwrt_release', str(self.release))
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

    def test_checksum_requires_the_exact_filename(self):
        name = 'immortalwrt-goldmont-plus-x86-64-combined-efi.img.gz'
        image = Path(self.tmp.name) / name
        image.write_bytes(b'firmware')
        digest = hashlib.sha256(b'firmware').hexdigest()
        sums = Path(self.tmp.name) / (name + '-sha256')
        sums.write_text(f'{digest}  {name}\n')
        self.assertEqual(self.run_bash(f'checkSha {name}').returncode, 0)
        for lines in (f'{digest}  {name}.other\n',
                      f'{digest}  {name}\n{digest}  {name}\n',
                      f'{digest}  ../{name}\n'):
            sums.write_text(lines)
            self.assertNotEqual(self.run_bash(f'checkSha {name}').returncode, 0)
        sums.write_text(f'{digest}  {name}\n')
        image.write_bytes(b'changed')
        self.assertNotEqual(self.run_bash(f'checkSha {name}').returncode, 0)

    def test_newest_matching_prerelease_is_selected(self):
        image = 'immortalwrt-goldmont-plus-x86-64-combined-efi.img.gz'
        def release(tag, names, draft=False):
            return {'tag_name': tag, 'draft': draft, 'assets': [{'name': n} for n in names]}
        releases = [
            release('ImmortalWrt_202612200900_123abcd', [image]),
            release('ImmortalWrt_202612190900_123abcd', [image, 'sha256sums']),
            release('ImmortalWrt_202612210900_123abcd', [image, 'sha256sums'], draft=True),
            release('ImmortalWrt_202612180900_123abcd', [image, 'sha256sums']),
            release('ImmortalWrt_generic_202612220900_123abcd', [image, 'sha256sums']),
        ]
        fixture = Path(self.tmp.name) / 'releases.json'
        fixture.write_text(json.dumps(releases))
        self.release.write_text("DISTRIB_VARIANT='goldmont-plus-x86-64'\n")
        mock = Path(self.tmp.name) / 'jsonfilter'
        mock.write_text('''#!/usr/bin/env python3
import json, re, sys
args = sys.argv[1:]
with open(args[args.index('-i') + 1]) as f: data = json.load(f)
expr = args[args.index('-e') + 1]
if re.fullmatch(r'@\\[\\d+\\]', expr):
    index = int(expr[2:-1])
    if index < len(data): print(json.dumps(data[index]))
elif expr == '@.assets[*].name':
    for asset in data.get('assets', []): print(asset['name'])
elif expr.startswith('@.'):
    value = data.get(expr[2:])
    if value is not None: print(str(value).lower() if isinstance(value, bool) else value)
''')
        mock.chmod(0o755)
        command = '''
githubRepo() { REPO_SLUG=owner/repo; }
curl() { while [ "$1" != -o ]; do shift; done; cp "$FIXTURE" "$2"; }
fetchRelease && jsonfilter -i "$REL_JSON" -e '@.tag_name'
'''
        env = {**os.environ, 'LIBRARY': str(self.library), 'FIXTURE': str(fixture),
               'PATH': self.tmp.name + ':' + os.environ['PATH']}
        result = subprocess.run(['bash', '-c', 'source "$LIBRARY"\n' + command],
                                env=env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), 'ImmortalWrt_202612190900_123abcd')


if __name__ == '__main__':
    unittest.main()
